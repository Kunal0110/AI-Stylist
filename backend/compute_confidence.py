#!/usr/bin/env python3
"""
Confidence Facts Computation Script

Calculates and upserts one confidence_facts row per golden product,
combining:
  - Return policy traffic light (from return_policies table)
  - Measurement reliability (from measurements_truth table)

Usage:
    ./venv/bin/python3 compute_confidence.py             # All products
    ./venv/bin/python3 compute_confidence.py --brand everlane
    ./venv/bin/python3 compute_confidence.py --dry-run
"""

import argparse
import logging
import os
import time
from datetime import datetime, timezone, timedelta

from dotenv import load_dotenv
from supabase import create_client, Client

from worker.return_policy_scorer import ReturnPolicyScorer, compute_measurement_reliability

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)
load_dotenv()


def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


# ---------------------------------------------------------------------------
# Data loaders
# ---------------------------------------------------------------------------

def load_return_policies(client: Client) -> dict:
    """Fetch all return policies keyed by brand name (lowercase)."""
    resp = client.table("return_policies").select("*").execute()
    return {r["brand"].lower(): r for r in (resp.data or [])}


def load_measurements_truth_brands(client: Client) -> set:
    """Fetch set of brand names that have measurement data."""
    resp = client.table("measurements_truth").select("brand").execute()
    return {r["brand"].lower() for r in (resp.data or [])}


def fetch_products_page(client: Client, limit: int, offset: int, brand: str = None) -> list:
    """Fetch a page of products from the products table."""
    query = client.table("products").select(
        "id, brand, name, category, gender, merged_ids"
    )
    if brand:
        query = query.eq("brand", brand)
    resp = query.range(offset, offset + limit - 1).execute()
    return resp.data or []


def fetch_sample_source_raw_data(client: Client, merged_ids: list) -> dict:
    """Fetch one source row's raw_data for final-sale detection."""
    if not merged_ids:
        return {}
    try:
        resp = client.table("product_sources") \
            .select("raw_data") \
            .in_("id", merged_ids[:3]) \
            .limit(1).execute()
        return resp.data[0].get("raw_data") or {} if resp.data else {}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Confidence computation
# ---------------------------------------------------------------------------

def compute_for_product(
    product: dict,
    policies: dict,
    measurements_brands: set,
    scorer: ReturnPolicyScorer,
    client: Client,
    dry_run: bool,
    fetch_raw: bool = False,
) -> bool:
    """
    Compute and upsert confidence_facts for a single product.
    Returns True on success.
    """
    product_id = product["id"]
    brand = (product.get("brand") or "").lower()
    name = product.get("name") or ""
    category = product.get("category") or ""
    merged_ids = product.get("merged_ids") or []

    # Get return policy for this brand
    policy = policies.get(brand)

    # For final-sale detection: fetch raw_data from one source
    raw_data = {}
    if fetch_raw and merged_ids:
        raw_data = fetch_sample_source_raw_data(client, merged_ids)

    # Score the product
    return_score = scorer.score_product(name, policy, raw_data)

    # Measurement reliability
    reliability, reliability_source = compute_measurement_reliability(
        brand, category, measurements_brands
    )

    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=7)

    # Compute badge list
    badges = []
    if reliability >= 0.85:
        badges.append("Verified Measurements")
    elif reliability >= 0.6:
        badges.append("AI Estimated")

    if return_score.traffic_light == "green" and return_score.free_returns:
        badges.append("Free Returns")
    elif return_score.traffic_light == "red" and return_score.final_sale:
        badges.append("Final Sale")

    if dry_run:
        logger.debug(
            f"  DRY-RUN {brand}/{name[:40]} → "
            f"{return_score.traffic_light} | score={return_score.return_score} | "
            f"reliability={reliability} | badges={badges}"
        )
        return True

    # Upsert into confidence_facts
    try:
        record = {
            "product_id": product_id,
            "measurement_reliability": reliability,
            "measurement_source": reliability_source,
            "return_summary": return_score.to_dict(),
            "computed_at": now.isoformat(),
            "expires_at": expires.isoformat(),
        }
        client.table("confidence_facts").upsert(
            record, on_conflict="product_id"
        ).execute()
        return True
    except Exception as e:
        logger.error(f"Failed to upsert confidence for {product_id}: {e}")
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Compute confidence_facts for all products")
    parser.add_argument("--brand", type=str, default=None,
                        help="Limit to a single brand")
    parser.add_argument("--dry-run", action="store_true",
                        help="Compute but do not write to DB")
    parser.add_argument("--batch-size", type=int, default=100,
                        help="Products per batch (default: 100)")
    parser.add_argument("--fetch-raw", action="store_true",
                        help="Fetch raw_data for final-sale detection (slower)")
    args = parser.parse_args()

    mode = "🔍 DRY-RUN" if args.dry_run else "✏️  WRITE"
    logger.info(f"🚀 Computing confidence facts [{mode}]")

    client = get_supabase_client()
    scorer = ReturnPolicyScorer()

    # Load lookup tables once
    logger.info("Loading return policies and measurement brands...")
    policies = load_return_policies(client)
    measurements_brands = load_measurements_truth_brands(client)
    logger.info(f"  {len(policies)} return policies loaded")
    logger.info(f"  {len(measurements_brands)} brands with measurement data")

    total_success = 0
    total_errors = 0
    offset = 0
    start_time = time.time()

    while True:
        products = fetch_products_page(client, args.batch_size, offset, args.brand)
        if not products:
            break

        for product in products:
            ok = compute_for_product(
                product, policies, measurements_brands,
                scorer, client, args.dry_run, args.fetch_raw,
            )
            if ok:
                total_success += 1
            else:
                total_errors += 1

        offset += len(products)
        elapsed = time.time() - start_time
        rate = total_success / elapsed if elapsed > 0 else 0
        logger.info(
            f"  Batch done — {total_success} ok, {total_errors} err "
            f"| offset={offset} | {rate:.0f} products/sec"
        )

        if len(products) < args.batch_size:
            break

    # Summary
    elapsed = time.time() - start_time
    logger.info("\n" + "=" * 60)
    if args.dry_run:
        logger.info("📋 DRY-RUN COMPLETE (no DB writes)")
    else:
        logger.info("📊 CONFIDENCE COMPUTATION COMPLETE")
    logger.info("=" * 60)
    logger.info(f"✅ Computed successfully : {total_success}")
    logger.info(f"❌ Errors               : {total_errors}")
    logger.info(f"⏱  Time                 : {elapsed:.1f}s")
    logger.info("=" * 60)

    if not args.dry_run:
        logger.info("✅ confidence_facts table updated. Verify with:")
        logger.info("   SELECT COUNT(*) FROM confidence_facts;")


if __name__ == "__main__":
    main()
