"""
run_nlp_sentiment.py - Backfill NLP Sentiment Scores

Reads raw review text from `product_reviews`, runs zero-shot classification
via DistilBERT (typeform/distilbert-base-uncased-mnli), and writes the
aggregated sentiment scores (fit, quality, comfort) into `confidence_facts`.

Usage:
    PYTHONPATH=. venv/bin/python run_nlp_sentiment.py [--limit 100] [--force]
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
sys.path.insert(0, os.path.dirname(__file__))

from supabase import create_client
from worker.nlp_sentiment import analyze_review_sentiments

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

MODEL_NAME = "typeform/distilbert-base-uncased-mnli"


def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
    return create_client(url, key)


def fetch_products_with_reviews(client, limit: int, force: bool):
    """
    Find product_source_ids that have reviews.
    If not force, skip products that already have sentiment_model set.
    """
    # Step 1: Get distinct product_source_ids from product_reviews
    resp = (
        client.table("product_reviews")
        .select("product_source_id")
        .limit(limit * 10)  # pull more to deduplicate
        .execute()
    )
    if not resp.data:
        logger.info("No reviews found in product_reviews table.")
        return []

    source_ids = list({r["product_source_id"] for r in resp.data if r.get("product_source_id")})
    logger.info(f"Found {len(source_ids)} products with reviews.")

    # Step 2: If not force, filter out those already analyzed
    if not force and source_ids:
        already = (
            client.table("confidence_facts")
            .select("product_id")
            .not_.is_("sentiment_model", "null")
            .execute()
        )
        already_ids = {r["product_id"] for r in (already.data or [])}
        source_ids = [s for s in source_ids if s not in already_ids]
        logger.info(f"After filtering already-analyzed: {len(source_ids)} remaining.")

    return source_ids[:limit]


def fetch_reviews_for_product(client, product_source_id: str, max_reviews: int = 10):
    """Fetch the top N review texts for a single product."""
    resp = (
        client.table("product_reviews")
        .select("review_text")
        .eq("product_source_id", product_source_id)
        .limit(max_reviews)
        .execute()
    )
    return [r["review_text"] for r in (resp.data or []) if r.get("review_text")]


def upsert_sentiment(client, product_id: str, scores: dict):
    """Write NLP sentiment scores into confidence_facts."""
    payload = {
        "product_id": product_id,
        "fit_sentiment": round(scores["fit_sentiment"], 4),
        "quality_sentiment": round(scores["quality_sentiment"], 4),
        "comfort_sentiment": round(scores["comfort_sentiment"], 4),
        "sentiment_model": MODEL_NAME,
        "sentiment_updated_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        client.table("confidence_facts").upsert(payload, on_conflict="product_id").execute()
    except Exception as e:
        logger.error(f"Failed to upsert sentiment for {product_id}: {e}")


def main():
    parser = argparse.ArgumentParser(description="Backfill NLP sentiment scores from product reviews")
    parser.add_argument("--limit", type=int, default=100, help="Max products to process")
    parser.add_argument("--force", action="store_true", help="Re-analyze even if already scored")
    args = parser.parse_args()

    client = get_supabase()
    product_ids = fetch_products_with_reviews(client, args.limit, args.force)

    if not product_ids:
        logger.info("No products to analyze. Exiting.")
        return

    logger.info(f"Processing {len(product_ids)} products through NLP pipeline...")
    success = 0
    for i, pid in enumerate(product_ids, 1):
        reviews = fetch_reviews_for_product(client, pid)
        if not reviews:
            continue

        try:
            scores = analyze_review_sentiments(reviews)
            upsert_sentiment(client, pid, scores)
            success += 1
            if i % 10 == 0:
                logger.info(f"  [{i}/{len(product_ids)}] processed. Last scores: {scores}")
        except Exception as e:
            logger.error(f"  [{i}/{len(product_ids)}] Failed for {pid}: {e}")

    logger.info(f"Done. {success}/{len(product_ids)} products analyzed successfully.")


if __name__ == "__main__":
    main()
