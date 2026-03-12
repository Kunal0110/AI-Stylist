"""
export_dpo_dataset.py — Phase 22B: DPO Alignment Dataset (Scaffold)

This script is a SCAFFOLD — activate when you have 1K+ records in
`user_outfit_interactions` (Phase 21 RLHF telemetry).

Builds Direct Preference Optimization (DPO) training pairs:
  - chosen: outfits the user SAVED or PURCHASED
  - rejected: outfits the user DISMISSED (or skipped entirely)

Each DPO record teaches the target model what YOUR users prefer, not just
what Llama 4 Scout thinks — this is the key alignment step.

Format: standard DPO .jsonl pairs compatible with HuggingFace TRL DPOTrainer

Usage (activate after 1K RLHF records):
    PYTHONPATH=. venv/bin/python export_dpo_dataset.py \\
        --output dpo_outfit_pairs.jsonl \\
        --min-interactions 1000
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

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert personal stylist with deep knowledge of fashion compatibility, \
fabric science, and color theory. Given a source garment and a candidate item, \
evaluate how well they pair together and explain why.\
"""

POSITIVE_ACTIONS = {"SAVED", "PURCHASED"}
NEGATIVE_ACTIONS = {"DISMISSED"}

# Reward weights mirror the confidence_facts schema
REWARD_WEIGHTS = {
    "VIEWED": 0.5,
    "DISMISSED": -1.0,
    "SAVED": 2.0,
    "PURCHASED": 5.0,
}


def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
    return create_client(url, key)


def check_data_readiness(client, min_interactions: int) -> tuple[int, bool]:
    """Verify we have enough telemetry data to build DPO pairs."""
    try:
        resp = client.table("user_outfit_interactions").select("id", count="exact").execute()
        count = resp.count or 0
        has_saved = client.table("user_outfit_interactions").select("id").in_("action_type", ["SAVED", "PURCHASED"]).limit(1).execute()
        has_dismissed = client.table("user_outfit_interactions").select("id").in_("action_type", ["DISMISSED"]).limit(1).execute()
        has_pairs = len(has_saved.data or []) > 0 and len(has_dismissed.data or []) > 0
        return count, count >= min_interactions and has_pairs
    except Exception as e:
        logger.error(f"Failed to check data readiness: {e}")
        return 0, False


def fetch_interaction_pairs(client, limit: int) -> list[dict]:
    """
    For each source garment, find saved/purchased (chosen) and dismissed (rejected) pairs.
    Returns pairs: {source_id, chosen_candidate_id, rejected_candidate_id, context}
    """
    # Get all positive interactions
    pos_resp = (
        client.table("user_outfit_interactions")
        .select("source_garment_id, recommended_candidate_id, action_type, context_data")
        .in_("action_type", list(POSITIVE_ACTIONS))
        .execute()
    )
    positives = pos_resp.data or []

    # Get all negative interactions
    neg_resp = (
        client.table("user_outfit_interactions")
        .select("source_garment_id, recommended_candidate_id, action_type, context_data")
        .in_("action_type", list(NEGATIVE_ACTIONS))
        .execute()
    )
    negatives = neg_resp.data or []

    # Index by source_garment_id
    pos_by_src: dict[str, list] = {}
    for p in positives:
        src = p["source_garment_id"]
        pos_by_src.setdefault(src, []).append(p)

    neg_by_src: dict[str, list] = {}
    for n in negatives:
        src = n["source_garment_id"]
        neg_by_src.setdefault(src, []).append(n)

    # Build pairs: for each source, cross-join chosen × rejected
    pairs = []
    for src_id, pos_list in pos_by_src.items():
        neg_list = neg_by_src.get(src_id, [])
        if not neg_list:
            continue  # Can't build preference pair without a negative
        for pos in pos_list:
            for neg in neg_list:
                if pos["recommended_candidate_id"] == neg["recommended_candidate_id"]:
                    continue
                pairs.append({
                    "source_garment_id": src_id,
                    "chosen_candidate_id": pos["recommended_candidate_id"],
                    "rejected_candidate_id": neg["recommended_candidate_id"],
                    "chosen_action": pos["action_type"],
                    "rejected_action": neg["action_type"],
                    "context": pos.get("context_data") or {},
                })
            if len(pairs) >= limit:
                break
        if len(pairs) >= limit:
            break

    return pairs[:limit]


def enrich_pair_with_descriptors(client, pair: dict) -> dict | None:
    """Fetch product metadata to build natural language descriptors for the pair."""
    try:
        # Fetch candidate names/categories
        ids_to_fetch = [pair["chosen_candidate_id"], pair["rejected_candidate_id"]]
        resp = (
            client.table("products")
            .select("id, name, brand, category, gender, color")
            .in_("id", ids_to_fetch)
            .execute()
        )
        prod_map = {p["id"]: p for p in (resp.data or [])}

        chosen = prod_map.get(pair["chosen_candidate_id"])
        rejected = prod_map.get(pair["rejected_candidate_id"])
        if not chosen or not rejected:
            return None

        # Fetch source garment
        src_resp = (
            client.table("user_wardrobe")
            .select("category, color, landmarks")
            .eq("id", pair["source_garment_id"])
            .maybe_single()
            .execute()
        )
        src = src_resp.data or {}
        src_desc = f"{src.get('color', '')} {src.get('category', '')}".strip() or "source garment"

        def _desc(p: dict) -> str:
            return f"{p.get('color', '')} {p.get('brand', '')} {p.get('name', '')}".strip()

        return {
            **pair,
            "source_descriptor": src_desc,
            "chosen_descriptor": _desc(chosen),
            "rejected_descriptor": _desc(rejected),
        }
    except Exception as e:
        logger.warning(f"Failed to enrich pair: {e}")
        return None


def format_dpo_record(enriched: dict) -> dict:
    """Format a DPO record in the TRL DPOTrainer expected format."""
    src = enriched["source_descriptor"]
    prompt = f"Source garment: {src}\nEvaluate a candidate outfit item and explain why it pairs well or poorly."

    def _response(cand_desc: str) -> str:
        return f"Candidate: {cand_desc}\n\nThis item {'pairs well' if cand_desc == enriched['chosen_descriptor'] else 'does not pair well'} with the {src}."

    return {
        "prompt": prompt,
        "chosen": _response(enriched["chosen_descriptor"]),
        "rejected": _response(enriched["rejected_descriptor"]),
        "metadata": {
            "source_id": enriched["source_garment_id"],
            "chosen_id": enriched["chosen_candidate_id"],
            "rejected_id": enriched["rejected_candidate_id"],
            "chosen_action": enriched["chosen_action"],
        }
    }


def main():
    parser = argparse.ArgumentParser(description="Export DPO dataset from RLHF telemetry")
    parser.add_argument("--output", type=str, default="dpo_outfit_pairs.jsonl")
    parser.add_argument("--limit", type=int, default=10000, help="Max DPO pairs to export")
    parser.add_argument("--min-interactions", type=int, default=1000,
                        help="Minimum total interactions required before export (readiness gate)")
    args = parser.parse_args()

    client = get_supabase()

    count, ready = check_data_readiness(client, args.min_interactions)
    logger.info(f"Current interaction count: {count} / {args.min_interactions} required")

    if not ready:
        logger.warning(
            f"⏳ DPO dataset not yet ready. Need {args.min_interactions} interactions "
            f"(currently {count}). Keep collecting telemetry via Phase 21 and re-run this "
            f"script once you've reached the threshold."
        )
        logger.info("Exiting — no data exported. This is expected behavior pre-launch.")
        return

    logger.info("✅ Data threshold met. Building DPO pairs...")

    raw_pairs = fetch_interaction_pairs(client, args.limit)
    logger.info(f"Found {len(raw_pairs)} raw preference pairs.")

    enriched_pairs = []
    for pair in raw_pairs:
        enriched = enrich_pair_with_descriptors(client, pair)
        if enriched:
            enriched_pairs.append(enriched)

    dpo_records = [format_dpo_record(e) for e in enriched_pairs]
    logger.info(f"Formatted {len(dpo_records)} DPO records.")

    with open(args.output, "w") as f:
        for rec in dpo_records:
            f.write(json.dumps(rec) + "\n")

    logger.info(f"✅ Exported {len(dpo_records)} DPO pairs → {args.output}")
    logger.info("   Ready for: HuggingFace TRL DPOTrainer")
    logger.info("   Target model: fine-tuned SFT checkpoint from Phase 22A")


if __name__ == "__main__":
    main()
