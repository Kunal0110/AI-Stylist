"""
Sprint 7: Tactile Aggregator

Reads per-review ABSA results from `product_reviews` and aggregates
them into `confidence_facts.tactile_distribution` (JSONB).

Only aggregated counts are stored long-term. Raw text expires in 30 days.
"""

import logging
from datetime import datetime, timezone
from typing import Optional
from supabase import Client

from worker.absa_analyzer import get_analyzer, ASPECTS, MODEL_VERSION, N_THRESHOLD_RELIABLE

logger = logging.getLogger(__name__)


def _empty_distribution() -> dict:
    """Return an empty distribution scaffold for all aspects."""
    return {
        aspect: {"positive": 0, "negative": 0, "neutral": 0, "n": 0}
        for aspect in ASPECTS
    }


def analyze_product_reviews(supabase: Client, product_source_id: str, batch_size: int = 16) -> int:
    """
    1. Fetch unanalyzed reviews for a product_source.
    2. Run ABSA on each.
    3. Store absa_result back into product_reviews.

    Returns number of reviews analyzed.
    """
    analyzer = get_analyzer()

    # Fetch unanalyzed reviews (analyzed_at IS NULL, not expired)
    result = (
        supabase.table("product_reviews")
        .select("id, review_text")
        .eq("product_source_id", product_source_id)
        .is_("analyzed_at", "null")
        .gt("expires_at", datetime.now(timezone.utc).isoformat())
        .limit(200)
        .execute()
    )

    reviews = result.data or []
    if not reviews:
        logger.info(f"No unanalyzed reviews for product_source {product_source_id}")
        return 0

    logger.info(f"Analyzing {len(reviews)} reviews for product_source {product_source_id}")

    analyzed = 0
    for i in range(0, len(reviews), batch_size):
        batch = reviews[i : i + batch_size]
        for review in batch:
            try:
                absa = analyzer.analyze_review(review["review_text"])
                supabase.table("product_reviews").update({
                    "absa_result": absa.to_dict(),
                    "absa_model_version": MODEL_VERSION,
                    "analyzed_at": datetime.now(timezone.utc).isoformat(),
                }).eq("id", review["id"]).execute()
                analyzed += 1
            except Exception as e:
                logger.warning(f"Failed to analyze review {review['id']}: {e}")

    logger.info(f"Analyzed {analyzed}/{len(reviews)} reviews.")
    return analyzed


def aggregate_tactile_distribution(supabase: Client, product_id: str, product_source_id: str) -> dict:
    """
    Aggregate all ABSA results for a product into a tactile_distribution dict.
    Writes the result to confidence_facts.tactile_distribution.

    Returns the resulting distribution dict.
    """
    # Fetch all analyzed reviews (not expired)
    result = (
        supabase.table("product_reviews")
        .select("absa_result")
        .eq("product_source_id", product_source_id)
        .not_.is_("analyzed_at", "null")
        .gt("expires_at", datetime.now(timezone.utc).isoformat())
        .execute()
    )

    reviews = result.data or []
    distribution = _empty_distribution()
    total = 0

    for row in reviews:
        absa = row.get("absa_result") or {}
        for aspect in ASPECTS:
            sentiment = absa.get(aspect)
            if sentiment in ("positive", "negative", "neutral"):
                distribution[aspect][sentiment] += 1
                distribution[aspect]["n"] += 1
        total += 1

    # Attach metadata
    distribution["computed_at"] = datetime.now(timezone.utc).isoformat()
    distribution["review_count"] = total
    distribution["model_version"] = MODEL_VERSION

    logger.info(f"Aggregated {total} reviews for product {product_id}.")

    # Upsert into confidence_facts
    try:
        existing = (
            supabase.table("confidence_facts")
            .select("id")
            .eq("product_id", product_id)
            .execute()
        )
        payload = {
            "product_id": product_id,
            "tactile_distribution": distribution,
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }
        if existing.data:
            supabase.table("confidence_facts").update(payload).eq("product_id", product_id).execute()
        else:
            supabase.table("confidence_facts").insert(payload).execute()

        logger.info(f"Upserted tactile_distribution for product {product_id}.")
    except Exception as e:
        logger.error(f"Failed to upsert confidence_facts: {e}")

    return distribution


def run_full_pipeline(supabase: Client, product_id: str, product_source_id: str) -> dict:
    """
    Full pipeline: analyze reviews → aggregate → upsert.
    Returns the final tactile_distribution.
    """
    logger.info(f"Running full ABSA pipeline for product {product_id}")
    analyze_product_reviews(supabase, product_source_id)
    return aggregate_tactile_distribution(supabase, product_id, product_source_id)


def purge_expired_reviews(supabase: Client) -> int:
    """
    Delete expired reviews (30-day retention window).
    Call this in a scheduled job (daily).
    """
    try:
        result = (
            supabase.table("product_reviews")
            .delete()
            .lt("expires_at", datetime.now(timezone.utc).isoformat())
            .execute()
        )
        count = len(result.data or [])
        logger.info(f"Purged {count} expired reviews.")
        return count
    except Exception as e:
        logger.error(f"Failed to purge expired reviews: {e}")
        return 0
