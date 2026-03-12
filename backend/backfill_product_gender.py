#!/usr/bin/env python3
"""
Backfill / repair products.gender from linked product_sources.

Usage:
  # Preview only
  python3 backfill_product_gender.py --limit 500

  # Apply changes
  python3 backfill_product_gender.py --limit 500 --apply
"""

from __future__ import annotations

import argparse
import os
from collections import Counter

from dotenv import load_dotenv
from supabase import create_client, Client

from worker.gender_inference import infer_gender
from worker.product_classifier import ProductClassifier


load_dotenv()


def get_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def infer_product_gender(
    client: Client,
    classifier: ProductClassifier,
    merged_ids: list[str],
    fallback_name: str,
    fallback_category: str,
) -> str:
    if not merged_ids:
        return infer_gender(raw_data={"name": fallback_name, "category": fallback_category})

    resp = (
        client.table("product_sources")
        .select("id,source,canonical_url,raw_data,normalized_title")
        .in_("id", merged_ids[:200])
        .execute()
    )
    rows = resp.data or []

    votes: Counter[str] = Counter()
    for row in rows:
        g, _, _ = classifier.classify_gender(
            raw_data=row.get("raw_data") or {},
            name=row.get("normalized_title") or "",
            canonical_url=row.get("canonical_url") or "",
            source=row.get("source") or "",
        )
        votes[g] += 1

    if not votes:
        return infer_gender(raw_data={"name": fallback_name, "category": fallback_category})

    # If strong mixed signals, mark unisex.
    if votes.get("men", 0) > 0 and votes.get("women", 0) > 0:
        return "unisex"
    if votes.get("men", 0) >= votes.get("women", 0):
        return "men" if votes.get("men", 0) > 0 else "unisex"
    return "women"


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill products.gender from product_sources")
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--apply", action="store_true", help="Write updates to DB")
    args = parser.parse_args()

    client = get_client()
    classifier = ProductClassifier()
    resp = (
        client.table("products")
        .select("id,name,category,gender,merged_ids")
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
        category = p.get("category") or ""
        current_gender = (p.get("gender") or "").strip().lower() or "unisex"
        merged_ids = p.get("merged_ids") or []

        try:
            inferred = infer_product_gender(client, classifier, merged_ids, name, category)
            if inferred != current_gender:
                changed += 1
                if args.apply:
                    client.table("products").update({"gender": inferred}).eq("id", pid).execute()
                print(f"[CHANGED] {pid[:8]} {current_gender} -> {inferred} :: {name[:60]}")
            else:
                unchanged += 1
        except Exception as e:
            errors += 1
            print(f"[ERROR] {pid}: {e}")

    mode = "APPLY" if args.apply else "DRY-RUN"
    print("\n=== Backfill Summary ===")
    print(f"Mode: {mode}")
    print(f"Processed: {len(products)}")
    print(f"Changed: {changed}")
    print(f"Unchanged: {unchanged}")
    print(f"Errors: {errors}")


if __name__ == "__main__":
    main()
