#!/usr/bin/env python3
"""
Identity Resolution Orchestration Script

Groups product_sources variant rows into canonical golden records
in the `products` table and sets `product_sources.product_id`.

Usage:
    # Dry-run (preview only, no DB writes)
    ./venv/bin/python3 resolve_identities.py --dry-run

    # Single brand
    ./venv/bin/python3 resolve_identities.py --source everlane --dry-run
    ./venv/bin/python3 resolve_identities.py --source everlane

    # Full run (all brands)
    ./venv/bin/python3 resolve_identities.py
"""

import argparse
import logging
import os
import time

from dotenv import load_dotenv
from supabase import create_client, Client

from worker.identity_resolver import IdentityResolver

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv()

# Brand processing order: smallest first so we can sanity-check before big runs
BRAND_ORDER = [
    'richer_poorer',    # 2 — fastest sanity check
    'outdoor_voices',   # 308
    'girlfriend',       # 306
    'everlane',         # 500
    'allbirds',         # 685
    'marine_layer',     # 2,233
    'taylor_stitch',    # 3,496
]


def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def get_all_brands(client: Client) -> list:
    """Fetch distinct source names from product_sources."""
    resp = client.table('product_sources').select('source').execute()
    return sorted({r['source'] for r in resp.data} if resp.data else [])


def main():
    parser = argparse.ArgumentParser(description='Resolve product identities into golden records')
    parser.add_argument('--source', type=str, default=None,
                        help='Process a single brand (e.g. everlane). Default: all brands.')
    parser.add_argument('--dry-run', action='store_true',
                        help='Preview groupings without writing to DB')
    args = parser.parse_args()

    mode = '🔍 DRY-RUN' if args.dry_run else '✏️  WRITE'
    logger.info(f"🚀 Starting identity resolution [{mode}]")

    client = get_supabase_client()
    resolver = IdentityResolver(client)

    # Determine which brands to process
    if args.source:
        brands = [args.source]
    else:
        # Use known order (smallest first), fall back to all DB sources
        all_db_brands = get_all_brands(client)
        brands = [b for b in BRAND_ORDER if b in all_db_brands]
        brands += [b for b in all_db_brands if b not in brands]

    logger.info(f"Brands to process: {brands}\n")

    total_golden = 0
    total_linked = 0
    total_skipped = 0
    total_errors = 0
    start_time = time.time()

    for brand in brands:
        logger.info(f"{'─'*60}")
        logger.info(f"Processing brand: {brand}")
        t0 = time.time()

        result = resolver.resolve_brand(brand, dry_run=args.dry_run)

        elapsed = time.time() - t0
        total_golden += result.golden_records
        total_linked += result.sources_linked
        total_skipped += result.skipped
        total_errors += result.errors

        logger.info(
            f"[{brand}] Done in {elapsed:.1f}s — "
            f"{result.golden_records} golden records, "
            f"{result.sources_linked} sources linked, "
            f"{result.skipped} skipped, "
            f"{result.errors} errors"
        )

    # Summary
    total_elapsed = time.time() - start_time
    logger.info("\n" + "=" * 60)
    if args.dry_run:
        logger.info("📋 DRY-RUN COMPLETE (no DB writes)")
    else:
        logger.info("📊 IDENTITY RESOLUTION COMPLETE")
    logger.info("=" * 60)
    logger.info(f"✅ Golden records created : {total_golden}")
    logger.info(f"🔗 Sources linked         : {total_linked}")
    logger.info(f"⊙  Skipped (exclusions)  : {total_skipped}")
    logger.info(f"❌ Errors                 : {total_errors}")
    logger.info(f"⏱  Time                  : {total_elapsed/60:.1f} min")
    if not args.dry_run and total_golden > 0:
        ratio = total_linked / total_golden
        logger.info(f"📐 Avg variants/product  : {ratio:.1f}")
    logger.info("=" * 60)

    if args.dry_run:
        logger.info("\n✅ Looks good? Run without --dry-run to apply changes.")


if __name__ == "__main__":
    main()
