#!/usr/bin/env python3
"""
Seed affiliate_feed_offers from:
1) existing products table (manual_seed), or
2) local CSV/JSON files (public/manual feed files)

Usage:
  python3 seed_affiliate_offers.py --from-products --limit 1000 --apply
  python3 seed_affiliate_offers.py --csv /path/feed.csv --network manual_seed --retailer "sample" --apply
  python3 seed_affiliate_offers.py --json /path/feed.json --network manual_seed --apply
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from dotenv import load_dotenv
from supabase import Client, create_client

from worker.category_taxonomy import infer_category
from worker.gender_inference import infer_gender

load_dotenv()


def get_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def _norm_gender(value: str | None) -> tuple[str | None, float, str]:
    if not value:
        return None, 0.0, "missing"
    g = infer_gender(raw_data={"gender": value}, normalized_title=str(value), canonical_url=None, source=None)
    g = (g or "").lower()
    if g == "men":
        return "male", 0.9, "heuristic"
    if g == "women":
        return "female", 0.9, "heuristic"
    if g == "unisex":
        return "unisex", 0.75, "heuristic"
    return "unknown", 0.4, "heuristic"


def _to_offer_payload(raw: dict[str, Any], *, network: str, retailer_default: str | None = None) -> dict[str, Any]:
    retailer = (raw.get("retailer") or raw.get("brand") or retailer_default or "unknown").strip()
    name = str(raw.get("name") or raw.get("title") or "").strip()
    ext_sku = str(raw.get("external_sku") or raw.get("sku") or raw.get("id") or name).strip()
    raw_cat = str(raw.get("category") or raw.get("product_type") or "").strip()
    cat = infer_category(name=name, raw_category=raw_cat)
    gender, gender_conf, gender_src = _norm_gender(raw.get("gender"))
    if not gender:
        inferred = infer_gender(
            raw_data=raw if isinstance(raw, dict) else {},
            normalized_title=name,
            canonical_url=raw.get("product_url") or raw.get("source_url"),
            source=retailer,
        )
        if inferred == "men":
            gender, gender_conf, gender_src = "male", 0.75, "inferred_from_text"
        elif inferred == "women":
            gender, gender_conf, gender_src = "female", 0.75, "inferred_from_text"
        elif inferred == "unisex":
            gender, gender_conf, gender_src = "unisex", 0.65, "inferred_from_text"
        else:
            gender, gender_conf, gender_src = "unknown", 0.35, "inferred_from_text"
    return {
        "network": network,
        "retailer": retailer or "unknown",
        "external_sku": ext_sku[:255],
        "name": name or "Unnamed product",
        "category": cat,
        "gender": gender,
        "gender_confidence": round(float(gender_conf), 4),
        "gender_source": gender_src,
        "category_confidence": 0.8 if cat and cat != "apparel" else 0.45,
        "category_source": "taxonomy_infer",
        "price": raw.get("price"),
        "currency": raw.get("currency") or "USD",
        "image_url": raw.get("image_url") or raw.get("primary_image_url"),
        "product_url": raw.get("product_url") or raw.get("source_url") or raw.get("buy_url"),
        "description": raw.get("description"),
        "commission_rate": raw.get("commission_rate"),
        "status": raw.get("status") or "active",
        "source_label": raw.get("source_label") or "manual_seed",
        "raw_payload": raw,
    }


def _iter_csv(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            yield dict(row)


def _iter_json(path: Path) -> Iterable[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        for row in data:
            if isinstance(row, dict):
                yield row
    elif isinstance(data, dict):
        items = data.get("items") or data.get("offers") or []
        for row in items:
            if isinstance(row, dict):
                yield row


def _seed_from_products(client: Client, limit: int) -> list[dict[str, Any]]:
    resp = (
        client.table("products")
        .select("id,name,brand,category,gender,price,currency,primary_image_url,source_url,description")
        .limit(limit)
        .execute()
    )
    rows = resp.data or []
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(_to_offer_payload(
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "brand": r.get("brand"),
                "category": r.get("category"),
                "gender": r.get("gender"),
                "price": r.get("price"),
                "currency": r.get("currency"),
                "primary_image_url": r.get("primary_image_url"),
                "source_url": r.get("source_url"),
                "description": r.get("description"),
                "source_label": "products_snapshot",
            },
            network="manual_seed",
        ))
    return out


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_insert(client: Client, table: str, payload: Any) -> None:
    try:
        client.table(table).insert(payload).execute()
    except Exception:
        pass


def _safe_update(client: Client, table: str, payload: dict[str, Any], **filters: Any) -> None:
    try:
        q = client.table(table).update(payload)
        for k, v in filters.items():
            q = q.eq(k, v)
        q.execute()
    except Exception:
        pass


def _write_product_history_from_payloads(client: Client, payloads: list[dict[str, Any]]) -> tuple[int, int]:
    price_rows: list[dict[str, Any]] = []
    availability_rows: list[dict[str, Any]] = []
    now_iso = _utcnow_iso()
    for p in payloads:
        raw = p.get("raw_payload") or {}
        product_id = raw.get("id")
        if not product_id:
            continue
        if p.get("price") is not None:
            price_rows.append({
                "product_id": product_id,
                "variant_id": None,
                "source": p.get("network") or "manual_seed",
                "source_url": p.get("product_url"),
                "price": p.get("price"),
                "currency": p.get("currency") or "USD",
                "observed_at": now_iso,
                "metadata": {"retailer": p.get("retailer"), "seeded": True},
            })
        availability_rows.append({
            "product_id": product_id,
            "variant_id": None,
            "source": p.get("network") or "manual_seed",
            "source_url": p.get("product_url"),
            "in_stock": str(p.get("status") or "active").lower() in {"active", "in_stock", "available", "true"},
            "availability_status": p.get("status") or "active",
            "sizes_in_stock": None,
            "observed_at": now_iso,
            "metadata": {"retailer": p.get("retailer"), "seeded": True},
        })
    for i in range(0, len(price_rows), 200):
        _safe_insert(client, "product_price_history", price_rows[i:i + 200])
    for i in range(0, len(availability_rows), 200):
        _safe_insert(client, "product_availability_history", availability_rows[i:i + 200])
    return len(price_rows), len(availability_rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="Seed affiliate_feed_offers from local/manual data")
    ap.add_argument("--from-products", action="store_true")
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--csv", type=str, default=None)
    ap.add_argument("--json", type=str, default=None)
    ap.add_argument("--network", type=str, default="manual_seed")
    ap.add_argument("--retailer", type=str, default=None)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    client = get_client()
    payloads: list[dict[str, Any]] = []

    if args.from_products:
        payloads.extend(_seed_from_products(client, args.limit))
    if args.csv:
        for row in _iter_csv(Path(args.csv)):
            payloads.append(_to_offer_payload(row, network=args.network, retailer_default=args.retailer))
    if args.json:
        for row in _iter_json(Path(args.json)):
            payloads.append(_to_offer_payload(row, network=args.network, retailer_default=args.retailer))

    if not payloads:
        raise RuntimeError("No input selected. Use --from-products and/or --csv/--json")

    print(f"Prepared {len(payloads)} affiliate offers.")
    if not args.apply:
        for row in payloads[:10]:
            print(json.dumps({k: row.get(k) for k in ['network','retailer','external_sku','name','category','gender','price']}, default=str))
        print("Dry-run mode. Re-run with --apply to write.")
        return

    inserted = 0
    ingest_run_id = str(uuid.uuid4())
    _safe_insert(client, "catalog_ingest_runs", {
        "id": ingest_run_id,
        "source_kind": "manual_seed" if args.from_products else "manual_import",
        "source_name": args.network if (args.csv or args.json) else "products_snapshot",
        "status": "running",
        "items_seen": len(payloads),
        "items_inserted": 0,
        "items_updated": 0,
        "items_skipped": 0,
        "items_errored": 0,
        "metadata": {
            "from_products": bool(args.from_products),
            "csv": args.csv,
            "json": args.json,
            "network": args.network,
            "retailer": args.retailer,
        },
        "started_at": _utcnow_iso(),
    })
    for i in range(0, len(payloads), 200):
        batch = payloads[i:i + 200]
        client.table("affiliate_feed_offers").upsert(
            batch,
            on_conflict="network,retailer,external_sku",
        ).execute()
        inserted += len(batch)
    price_hist_count, avail_hist_count = _write_product_history_from_payloads(client, payloads)
    _safe_update(client, "catalog_ingest_runs", {
        "status": "completed",
        "items_inserted": inserted,
        "items_updated": 0,
        "items_skipped": 0,
        "items_errored": 0,
        "completed_at": _utcnow_iso(),
        "metadata": {
            "price_history_rows": price_hist_count,
            "availability_history_rows": avail_hist_count,
            "from_products": bool(args.from_products),
        },
    }, id=ingest_run_id)
    print(f"Upserted {inserted} rows into affiliate_feed_offers")
    print(f"Wrote {price_hist_count} price history rows and {avail_hist_count} availability history rows")


if __name__ == "__main__":
    main()
