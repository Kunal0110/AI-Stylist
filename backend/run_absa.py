"""
Sprint 7: CLI Runner for ABSA Pipeline

Usage:
  python run_absa.py --product-id <uuid> --source-id <uuid>
  python run_absa.py --all --limit 10
  python run_absa.py --purge
"""

import os
import sys
import argparse
import logging
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.dirname(__file__))
from worker.tactile_aggregator import run_full_pipeline, purge_expired_reviews


def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set.")
    return create_client(url, key)


def run_single(supabase, product_id: str, source_id: str):
    print(f"\n🔬 Running ABSA pipeline for product {product_id[:8]}...\n")
    dist = run_full_pipeline(supabase, product_id, source_id)

    print("📊 Tactile Distribution:")
    print("-" * 50)
    aspects = ["softness", "fabric", "stretch", "durability", "fit", "sizing"]
    for aspect in aspects:
        d = dist.get(aspect, {})
        n = d.get("n", 0)
        pos = d.get("positive", 0)
        neg = d.get("negative", 0)
        reliability = "✅ reliable" if n >= 20 else "⚠️  low data (< 20 reviews)"
        if n > 0:
            pct = round(pos / n * 100)
            bar = "█" * (pct // 5) + "░" * (20 - pct // 5)
            print(f"  {aspect:12s}: [{bar}] {pct}% positive  (n={n}) {reliability}")
        else:
            print(f"  {aspect:12s}: No data")
    print(f"\n  Total reviews: {dist.get('review_count', 0)}")
    print(f"  Model: {dist.get('model_version', 'unknown')}")
    print("-" * 50)


def run_all(supabase, limit: int):
    print(f"\n🔬 Running ABSA pipeline for up to {limit} products...\n")
    # Get products that have reviews but no tactile distribution
    result = (
        supabase.table("product_sources")
        .select("id, product_id, canonical_url")
        .not_.is_("product_id", "null")
        .limit(limit)
        .execute()
    )
    sources = result.data or []
    print(f"Found {len(sources)} product sources.\n")
    for i, src in enumerate(sources, 1):
        if not src.get("product_id"):
            continue
        print(f"[{i}/{len(sources)}] Processing {src['canonical_url'][:60]}...")
        try:
            run_full_pipeline(supabase, src["product_id"], src["id"])
            print(f"  ✅ Done")
        except Exception as e:
            print(f"  ❌ Error: {e}")


def main():
    parser = argparse.ArgumentParser(description="Run ABSA pipeline for product reviews")
    parser.add_argument("--product-id", help="Product ID (UUID) to analyze")
    parser.add_argument("--source-id", help="Product Source ID (UUID) to pull reviews from")
    parser.add_argument("--all", action="store_true", help="Run for all products")
    parser.add_argument("--limit", type=int, default=10, help="Limit for --all mode")
    parser.add_argument("--purge", action="store_true", help="Delete expired reviews")
    args = parser.parse_args()

    supabase = get_supabase()

    if args.purge:
        n = purge_expired_reviews(supabase)
        print(f"✅ Purged {n} expired reviews.")

    elif args.all:
        run_all(supabase, args.limit)

    elif args.product_id and args.source_id:
        run_single(supabase, args.product_id, args.source_id)

    else:
        parser.print_help()
        print("\n💡 Example: python run_absa.py --product-id <uuid> --source-id <uuid>")
        sys.exit(1)


if __name__ == "__main__":
    main()
