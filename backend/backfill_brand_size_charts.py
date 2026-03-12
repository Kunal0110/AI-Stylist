"""
Backfill measurements_truth for brands already present in the products table.

Uses the existing brand-specific scraper implementation in worker/scrapers/size_chart_scraper.py
and reports unsupported brands so you can expand parser coverage deliberately.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client

import sys

ROOT = Path(__file__).resolve().parent
sys.path.append(str(ROOT / "worker" / "scrapers"))
from size_chart_scraper import SizeChartScraper  # type: ignore


BRAND_KEY_MAP = {
    "everlane": "everlane",
    "allbirds": "allbirds",
    "outdoor voices": "outdoor_voices",
    "outdoor_voices": "outdoor_voices",
    "marine layer": "marine_layer",
    "marine_layer": "marine_layer",
    "girlfriend": "girlfriend_collective",
    "girlfriend collective": "girlfriend_collective",
    "girlfriend_collective": "girlfriend_collective",
    "richer poorer": "richer_poorer",
    "richer-poorer": "richer_poorer",
    "richer_poorer": "richer_poorer",
    "taylor stitch": "taylor_stitch",
    "taylor_stitch": "taylor_stitch",
    "pistol lake": "pistol_lake",
    "pistol_lake": "pistol_lake",
}


def _normalize_brand(s: str | None) -> str:
    return (s or "").strip().lower()


def _map_brand_to_scraper_key(brand: str) -> str | None:
    b = _normalize_brand(brand)
    if b in BRAND_KEY_MAP:
        return BRAND_KEY_MAP[b]
    b2 = b.replace("-", " ").replace("_", " ")
    return BRAND_KEY_MAP.get(b2)


def _load_env():
    # prefer backend/.env if present, then repo root .env
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT.parent / ".env", override=False)


def _client():
    _load_env()
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY are required (root .env supported).")
    return create_client(url, key)


def _fetch_catalog_brands(supabase) -> Counter:
    offset = 0
    counts: Counter = Counter()
    while True:
        rows = (
            supabase.table("products")
            .select("brand")
            .range(offset, offset + 999)
            .execute()
            .data
            or []
        )
        if not rows:
            break
        for r in rows:
            b = _normalize_brand(r.get("brand"))
            if b:
                counts[b] += 1
        offset += len(rows)
        if len(rows) < 1000:
            break
    return counts


def _upsert_chart(supabase, chart: dict) -> bool:
    payload = {
        "brand": chart["brand"],
        "category": chart["category"],
        "gender": chart["gender"],
        "region": chart.get("region") or "US",
        "size_data": chart.get("size_data") or {},
        "source_url": chart.get("source_url"),
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "confidence_score": chart.get("confidence_score") or 0.8,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        supabase.table("measurements_truth").upsert(
            payload,
            on_conflict="brand,category,gender,region",
        ).execute()
        return True
    except Exception as e:
        print(f"  ✗ upsert failed for {payload['brand']} {payload['gender']} {payload['category']}: {e}")
        return False


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Write to measurements_truth (default is dry-run scrape + report).")
    parser.add_argument("--brands", nargs="*", default=None, help="Optional explicit brand names (catalog names).")
    parser.add_argument("--limit", type=int, default=50, help="Max mapped brands to process.")
    args = parser.parse_args()

    supabase = _client()
    catalog_counts = _fetch_catalog_brands(supabase)
    print(f"Catalog brands in products: {len(catalog_counts)}")

    target_brands = [b for b, _ in catalog_counts.most_common()] if not args.brands else [_normalize_brand(b) for b in args.brands]
    mapped = []
    unsupported = []
    seen_keys = set()
    for b in target_brands:
        key = _map_brand_to_scraper_key(b)
        if not key:
            unsupported.append((b, catalog_counts.get(b, 0)))
            continue
        if key in seen_keys:
            continue
        seen_keys.add(key)
        mapped.append((b, key, catalog_counts.get(b, 0)))
    mapped = mapped[: max(1, args.limit)]

    print("\nMapped brands (catalog -> scraper key):")
    for b, key, n in mapped:
        print(f"  {b} ({n} products) -> {key}")

    print("\nUnsupported brands (top 30):")
    for b, n in sorted(unsupported, key=lambda x: x[1], reverse=True)[:30]:
        print(f"  {b}: {n}")

    total_found = 0
    total_upserted = 0
    scraped_dump: dict[str, list[dict]] = {}

    with SizeChartScraper() as scraper:
        for catalog_brand, scraper_key, n in mapped:
            print(f"\n=== Scraping size charts for {catalog_brand} via {scraper_key} ({n} products) ===")
            try:
                charts = scraper.scrape_brand(scraper_key)
            except Exception as e:
                print(f"  ✗ scrape failed: {e}")
                continue
            print(f"  Found {len(charts)} chart(s)")
            total_found += len(charts)
            scraped_dump[scraper_key] = charts
            if args.apply:
                for chart in charts:
                    if _upsert_chart(supabase, chart):
                        total_upserted += 1

    out_dir = ROOT / "data" / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "size_chart_backfill_report.json"
    out_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "mapped_brands": [{"catalog_brand": b, "scraper_key": k, "product_count": n} for b, k, n in mapped],
                "unsupported_brands": [{"brand": b, "product_count": n} for b, n in sorted(unsupported, key=lambda x: x[1], reverse=True)],
                "total_found": total_found,
                "total_upserted": total_upserted if args.apply else None,
                "apply": bool(args.apply),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nReport written: {out_path}")
    print(f"Charts found: {total_found}")
    if args.apply:
        print(f"Rows upserted: {total_upserted}")
    else:
        print("Dry run only (use --apply to upsert into measurements_truth)")


if __name__ == "__main__":
    main()

