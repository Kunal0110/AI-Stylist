#!/usr/bin/env python3
"""
Backfill / normalize products.category into canonical taxonomy buckets.

Usage:
  python3 backfill_product_category.py --limit 2000
  python3 backfill_product_category.py --limit 2000 --apply
"""

from __future__ import annotations

import argparse
import os
from collections import Counter

from dotenv import load_dotenv
from supabase import create_client, Client

from worker.category_taxonomy import infer_category
from worker.product_classifier import ProductClassifier

load_dotenv()


def get_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def infer_from_sources(
    client: Client,
    classifier: ProductClassifier,
    merged_ids: list[str],
    fallback_name: str,
    fallback_category: str,
) -> str:
    if not merged_ids:
        return infer_category(name=fallback_name, raw_category=fallback_category)

    resp = (
        client.table("product_sources")
        .select("id,normalized_title,raw_data")
        .in_("id", merged_ids[:200])
        .execute()
    )
    rows = resp.data or []

    votes: Counter[str] = Counter()
    for row in rows:
        raw = row.get("raw_data") or {}
        src_category = raw.get("product_type") or raw.get("category") or ""
        title = row.get("normalized_title") or raw.get("name") or ""
        cat, _, _ = classifier.classify_category(
            name=title,
            raw_category=str(src_category),
            brand=raw.get("brand") if isinstance(raw.get("brand"), str) else None,
            description=raw.get("description") if isinstance(raw.get("description"), str) else None,
        )
        votes[cat] += 1

    if votes:
        return votes.most_common(1)[0][0]
    cat, _, _ = classifier.classify_category(name=fallback_name, raw_category=fallback_category)
    return cat


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill products.category")
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    client = get_client()
    classifier = ProductClassifier()
    resp = (
        client.table("products")
        .select("id,name,category,merged_ids")
        .range(args.offset, args.offset + args.limit - 1)
        .execute()
    )
    products = resp.data or []

    changed = 0
    unchanged = 0
    errors = 0

    for p in products:
        pid = p.get("id")
        name = p.get("name") or ""
        current = (p.get("category") or "").strip().lower() or "apparel"
        merged_ids = p.get("merged_ids") or []
        try:
            inferred = infer_from_sources(client, classifier, merged_ids, name, current)
            if inferred != current:
                changed += 1
                if args.apply:
                    client.table("products").update({"category": inferred}).eq("id", pid).execute()
                print(f"[CHANGED] {pid[:8]} {current} -> {inferred} :: {name[:60]}")
            else:
                unchanged += 1
        except Exception as e:
            errors += 1
            print(f"[ERROR] {pid}: {e}")

    print("\n=== Category Backfill Summary ===")
    print(f"Mode: {'APPLY' if args.apply else 'DRY-RUN'}")
    print(f"Processed: {len(products)}")
    print(f"Changed: {changed}")
    print(f"Unchanged: {unchanged}")
    print(f"Errors: {errors}")


if __name__ == "__main__":
    main()
