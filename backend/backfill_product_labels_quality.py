#!/usr/bin/env python3
"""
Backfill product gender/category labels + confidence/source fields, and write
auditable classification facts.

Usage:
  python3 backfill_product_labels_quality.py --limit 500
  python3 backfill_product_labels_quality.py --limit 500 --apply
"""

from __future__ import annotations

import argparse
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from supabase import Client, create_client

from worker.product_classifier import ProductClassifier

load_dotenv()


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def _normalize_gender(g: str) -> str:
    s = (g or "").strip().lower()
    if s in {"men", "male", "man"}:
        return "male"
    if s in {"women", "female", "woman"}:
        return "female"
    if s in {"unisex", "unknown"}:
        return s
    return "unknown"


def _norm_text(s: str | None) -> str | None:
    if not s:
        return None
    out = re.sub(r"\s+", " ", str(s).strip().lower())
    return out or None


def _weighted_vote(pairs: list[tuple[str, float]]) -> tuple[str, float]:
    if not pairs:
        return "unknown", 0.0
    scores: dict[str, float] = defaultdict(float)
    total = 0.0
    for label, conf in pairs:
        if not label:
            continue
        w = max(0.0, float(conf or 0.0))
        scores[label] += w
        total += w
    if not scores:
        return "unknown", 0.0
    label = max(scores.keys(), key=lambda k: scores[k])
    confidence = (scores[label] / total) if total > 0 else 0.0
    return label, round(float(confidence), 4)


def _fetch_products(client: Client, limit: int, offset: int) -> list[dict[str, Any]]:
    resp = (
        client.table("products")
        .select("id,name,brand,category,gender,merged_ids,gender_override,category_override")
        .range(offset, offset + limit - 1)
        .execute()
    )
    return resp.data or []


def _fetch_sources_by_product(client: Client, product_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if not product_ids:
        return out
    for i in range(0, len(product_ids), 100):
        batch = product_ids[i:i + 100]
        resp = (
            client.table("product_sources")
            .select("id,product_id,source,canonical_url,raw_data,normalized_title")
            .in_("product_id", batch)
            .limit(2000)
            .execute()
        )
        for row in (resp.data or []):
            pid = row.get("product_id")
            if pid:
                out[str(pid)].append(row)
    return out


def _classify_product(
    classifier: ProductClassifier,
    product: dict[str, Any],
    source_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    name = str(product.get("name") or "")
    brand = str(product.get("brand") or "")
    current_category = str(product.get("category") or "")

    gender_votes: list[tuple[str, float]] = []
    category_votes: list[tuple[str, float]] = []
    gender_fact_source = "ensemble_product_sources"
    category_fact_source = "ensemble_product_sources"

    for row in source_rows:
        raw = row.get("raw_data") or {}
        title = str(row.get("normalized_title") or raw.get("name") or name)
        canonical_url = row.get("canonical_url") or ""
        source_name = row.get("source") or ""
        g, gsrc, gconf = classifier.classify_gender(
            raw_data=raw if isinstance(raw, dict) else {},
            name=title,
            canonical_url=canonical_url,
            source=source_name,
        )
        c, csrc, cconf = classifier.classify_category(
            name=title,
            raw_category=str((raw if isinstance(raw, dict) else {}).get("category") or (raw if isinstance(raw, dict) else {}).get("product_type") or current_category),
            brand=brand,
            description=((raw if isinstance(raw, dict) else {}).get("description") if isinstance((raw if isinstance(raw, dict) else {}).get("description"), str) else None),
        )
        gender_votes.append((_normalize_gender(g), float(gconf)))
        category_votes.append((str(c or "").strip().lower() or "apparel", float(cconf)))
        # keep last non-fallback source label for provenance readability
        if gsrc:
            gender_fact_source = f"classifier:{gsrc}"
        if csrc:
            category_fact_source = f"classifier:{csrc}"

    if not source_rows:
        g, gsrc, gconf = classifier.classify_gender(raw_data={}, name=name, canonical_url=None, source=brand)
        c, csrc, cconf = classifier.classify_category(name=name, raw_category=current_category, brand=brand, description=None)
        gender_votes.append((_normalize_gender(g), float(gconf)))
        category_votes.append((str(c or "").strip().lower() or "apparel", float(cconf)))
        gender_fact_source = f"classifier:{gsrc}"
        category_fact_source = f"classifier:{csrc}"

    gender_label, gender_conf = _weighted_vote(gender_votes)
    category_label, category_conf = _weighted_vote(category_votes)
    return {
        "gender": gender_label,
        "gender_confidence": gender_conf,
        "gender_source": gender_fact_source,
        "category": category_label,
        "category_confidence": category_conf,
        "category_source": category_fact_source,
        "normalized_brand": _norm_text(brand),
        "normalized_name": _norm_text(name),
    }


def _write_facts(client: Client, product_id: str, labels: dict[str, Any], now_iso: str) -> None:
    try:
        client.table("product_classification_facts").update({"is_current": False}).eq("product_id", product_id).in_("fact_type", ["gender", "category"]).eq("is_current", True).execute()
    except Exception:
        pass
    payloads = [
        {
            "product_id": product_id,
            "fact_type": "gender",
            "value": labels.get("gender"),
            "confidence": labels.get("gender_confidence"),
            "source": labels.get("gender_source") or "backfill",
            "model_name": "product_classifier",
            "model_version": os.getenv("PRODUCT_CLASSIFIER_LLM_MODEL", "gpt-4o-mini"),
            "pipeline_version": "sprint17_backfill_v1",
            "is_current": True,
            "metadata": {"task": "backfill_product_labels_quality"},
            "computed_at": now_iso,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        {
            "product_id": product_id,
            "fact_type": "category",
            "value": labels.get("category"),
            "confidence": labels.get("category_confidence"),
            "source": labels.get("category_source") or "backfill",
            "model_name": "product_classifier",
            "model_version": os.getenv("PRODUCT_CLASSIFIER_LLM_MODEL", "gpt-4o-mini"),
            "pipeline_version": "sprint17_backfill_v1",
            "is_current": True,
            "metadata": {"task": "backfill_product_labels_quality"},
            "computed_at": now_iso,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
    ]
    try:
        client.table("product_classification_facts").insert(payloads).execute()
    except Exception as e:
        print(f"[WARN] facts insert failed for {product_id[:8]}: {e}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Backfill products gender/category quality fields + classification facts")
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--apply", action="store_true", help="Persist updates")
    ap.add_argument("--skip-facts", action="store_true", help="Do not insert product_classification_facts")
    args = ap.parse_args()

    client = get_client()
    classifier = ProductClassifier()

    products = _fetch_products(client, args.limit, args.offset)
    if not products:
        print("No products found.")
        return
    source_map = _fetch_sources_by_product(client, [str(p["id"]) for p in products if p.get("id")])

    processed = changed = unchanged = errors = 0
    now_iso = _utcnow_iso()
    for p in products:
        try:
            pid = str(p.get("id"))
            labels = _classify_product(classifier, p, source_map.get(pid, []))

            current_gender = _normalize_gender(str(p.get("gender") or "unknown"))
            current_category = str(p.get("category") or "").strip().lower() or "apparel"

            update_payload = {
                "gender": labels["gender"],
                "gender_confidence": labels["gender_confidence"],
                "gender_source": labels["gender_source"],
                "gender_last_verified_at": now_iso,
                "category": labels["category"],
                "category_confidence": labels["category_confidence"],
                "category_source": labels["category_source"],
                "category_last_verified_at": now_iso,
                "normalized_brand": labels["normalized_brand"],
                "normalized_name": labels["normalized_name"],
            }
            is_changed = (
                current_gender != labels["gender"]
                or current_category != labels["category"]
                or not p.get("gender_override") and p.get("gender") is None
                or not p.get("category_override") and not p.get("category")
            )
            processed += 1
            if is_changed:
                changed += 1
            else:
                unchanged += 1

            if args.apply:
                client.table("products").update(update_payload).eq("id", pid).execute()
                if not args.skip_facts:
                    _write_facts(client, pid, labels, now_iso)

            print(
                f"[{'CHANGED' if is_changed else 'OK'}] {pid[:8]} "
                f"gender={current_gender}->{labels['gender']}({labels['gender_confidence']:.2f}) "
                f"category={current_category}->{labels['category']}({labels['category_confidence']:.2f}) "
                f"{(p.get('name') or '')[:60]}"
            )
        except Exception as e:
            errors += 1
            print(f"[ERROR] {p.get('id')}: {e}")

    print("\n=== Product Label Quality Backfill Summary ===")
    print(f"Mode: {'APPLY' if args.apply else 'DRY-RUN'}")
    print(f"Processed: {processed}")
    print(f"Changed: {changed}")
    print(f"Unchanged: {unchanged}")
    print(f"Errors: {errors}")


if __name__ == "__main__":
    main()

