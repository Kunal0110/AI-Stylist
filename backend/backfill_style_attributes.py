"""
Backfill product_style_attributes from product text using LLM + fallback rules.
"""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv
from supabase import create_client

from worker.style_attribute_extractor import StyleAttributeExtractor


def get_client():
    load_dotenv()
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY are required")
    return create_client(url, key)


def run(limit: int = 300, offset: int = 0):
    client = get_client()
    extractor = StyleAttributeExtractor()

    rows = (
        client.table("products")
        .select("id,name,description,brand,category")
        .range(offset, offset + limit - 1)
        .execute()
        .data
        or []
    )
    if not rows:
        print("No products found.")
        return

    ok = 0
    for row in rows:
        attrs = extractor.extract(
            name=row.get("name") or "",
            description=row.get("description"),
            category=row.get("category"),
            brand=row.get("brand"),
        )
        payload = {
            "product_id": row.get("id"),
            "style_tags": attrs.get("style_tags") or [],
            "fabric_tags": attrs.get("fabric_tags") or [],
            "occasion_tags": attrs.get("occasion_tags") or [],
            "color_theory_tags": attrs.get("color_theory_tags") or [],
            "confidence": float(attrs.get("confidence") or 0.5),
            "source": attrs.get("source") or "keyword_rules",
            "model_name": os.getenv("STYLE_ATTR_LLM_MODEL", "gpt-4o-mini"),
            "model_version": os.getenv("STYLE_ATTR_MODEL_VERSION", "v1"),
            "metadata": {"name": row.get("name"), "category": row.get("category")},
        }
        try:
            client.table("product_style_attributes").upsert(payload, on_conflict="product_id").execute()
            ok += 1
        except Exception:
            pass
    print(f"Style attributes backfill done: {ok}/{len(rows)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill style attributes")
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    try:
        run(limit=args.limit, offset=args.offset)
    except Exception as e:
        print(f"Failed: {e}")
        sys.exit(1)

