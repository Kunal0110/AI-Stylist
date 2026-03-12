"""
export_sft_dataset.py — Phase 22A: Self-Distillation Bootstrap

Mines high-confidence outfit pairing decisions already graded by the LangGraph
+ Llama 4 Scout pipeline and exports them as SFT (Supervised Fine-Tuning) .jsonl
data suitable for LoRA training via HuggingFace SFTTrainer or unsloth.

Each training record teaches the target model (Qwen-2.5-7B / Llama-3-8B) to:
  INPUT:  source garment description + structured strategy + candidate description
  OUTPUT: why_this_works reasoning + score_percentage + styling_tip + fabric_reason

Usage:
    PYTHONPATH=. venv/bin/python export_sft_dataset.py \\
        --limit 5000 \\
        --min-score 65 \\
        --output sft_outfit_pairs.jsonl

The output file is ready for:
    unsloth SFTTrainer / HuggingFace TRL SFTTrainer
    with dataset_text_field="text" or messages format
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

# ---------------------------------------------------------------------------
# Chat-format prompt templates for the SFT pairs
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """\
You are an expert personal stylist with deep knowledge of fashion compatibility, \
fabric science, and color theory. Given a source garment and a candidate item, \
evaluate how well they pair together and explain why.\
"""

def _build_user_prompt(record: dict) -> str:
    src = record.get("source_descriptor", "")
    cand = record.get("candidate_descriptor", "")
    strategy = record.get("structured_strategy", {})
    occasion = record.get("occasion", "")
    style_goal = record.get("style_goal", "")

    lines = [
        f"Source garment: {src}",
        f"Candidate item: {cand}",
    ]
    if occasion:
        lines.append(f"Occasion: {occasion}")
    if style_goal:
        lines.append(f"Style goal: {style_goal}")
    if strategy:
        pref_colors = strategy.get("preferred_color_palette", [])
        pref_fabrics = strategy.get("preferred_fabrics", [])
        avoid = strategy.get("avoid_patterns", [])
        if pref_colors:
            lines.append(f"Preferred colors: {', '.join(pref_colors[:3])}")
        if pref_fabrics:
            lines.append(f"Preferred fabrics: {', '.join(pref_fabrics[:3])}")
        if avoid:
            lines.append(f"Patterns to avoid: {', '.join(avoid[:2])}")

    return "\n".join(lines)


def _build_assistant_response(record: dict) -> str:
    score = record.get("score_percentage", 0)
    why = record.get("why_this_works", "")
    tip = record.get("styling_tip", "")
    fabric = record.get("fabric_reason", "")
    fit = record.get("fit_reason", "")

    parts = []
    if why:
        parts.append(f"**Why this works:** {why}")
    if fabric:
        parts.append(f"**Fabric:** {fabric}")
    if fit:
        parts.append(f"**Fit:** {fit}")
    if tip:
        parts.append(f"**Styling tip:** {tip}")
    parts.append(f"**Match score:** {score}/100")

    return "\n\n".join(parts)


def fetch_graded_pairs(client, limit: int, min_score: int) -> list[dict]:
    """
    Fetch high-confidence outfit pairing records from the database.
    We look for records in outfit_evaluations or the llm_eval_result columns
    stored from previous recommendation sessions.
    """
    records = []

    # Strategy: scan product_sources with llm_eval_result populated
    # Build virtual pairs by cross-joining wardrobe items with their
    # already-computed recommendation outputs stored in a dedicated table.
    # For now, we mine from outfit_recommendation_log if it exists,
    # otherwise we generate fresh using the recommender.
    try:
        resp = (
            client.table("outfit_recommendation_log")
            .select("*")
            .gte("score_percentage", min_score)
            .not_.is_("why_this_works", "null")
            .not_.is_("candidate_descriptor", "null")
            .order("score_percentage", desc=True)
            .limit(limit)
            .execute()
        )
        if resp.data:
            logger.info(f"Found {len(resp.data)} records in outfit_recommendation_log.")
            return resp.data
    except Exception as e:
        logger.warning(f"outfit_recommendation_log not found or failed: {e}")

    logger.info("outfit_recommendation_log not available. Will generate pairs via live pipeline.")
    return []


def generate_sft_via_pipeline(client, limit: int, min_score: int) -> list[dict]:
    """
    Run the live LangGraph recommender over a sample of wardrobe items
    and collect the high-confidence pairs as SFT training records.
    """
    from worker.recommender import Recommender, SimilarityFilters

    rec = Recommender(client)

    # Fetch a random sample of wardrobe items
    resp = (
        client.table("user_wardrobe")
        .select("id, category, color")
        .not_.is_("embedding", "null")
        .limit(100)
        .execute()
    )
    wardrobe_items = resp.data or []
    logger.info(f"Sampling from {len(wardrobe_items)} wardrobe items...")

    sft_records = []

    for item in wardrobe_items:
        if len(sft_records) >= limit:
            break
        try:
            filters = SimilarityFilters(compatibility_mode=True)
            results = rec.find_similar(item["id"], limit=8, filters=filters)

            for r in results:
                compat = r.compatibility or {}
                score_pct = float(compat.get("style_match_score", 0)) * 100
                why = compat.get("why_this_works", "")
                tip = compat.get("styling_tip", "")
                fabric = compat.get("fabric_reason", "")
                cand_desc = compat.get("candidate_descriptor", "")
                llm_result = getattr(r, "llm_eval_result", None) or {}

                if not why or score_pct < min_score:
                    continue

                # Build source descriptor from wardrobe item
                src_item = rec._get_wardrobe_item(item["id"]) or {}
                landmarks = src_item.get("landmarks") or {}
                src_desc = f"{item.get('color', '')} {item.get('category', '')}".strip()
                if landmarks.get("garment_type"):
                    src_desc = landmarks["garment_type"]

                record = {
                    "source_id": item["id"],
                    "candidate_id": r.product_id,
                    "source_descriptor": src_desc,
                    "candidate_descriptor": cand_desc or f"{r.color or ''} {r.name or ''}".strip(),
                    "why_this_works": why,
                    "styling_tip": tip,
                    "fabric_reason": fabric,
                    "fit_reason": llm_result.get("fit_reason", ""),
                    "score_percentage": round(score_pct, 1),
                    "structured_strategy": {},
                    "occasion": filters.occasion or "",
                    "style_goal": filters.style_goal or "",
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                }
                sft_records.append(record)

        except Exception as e:
            logger.warning(f"Failed to process item {item['id']}: {e}")
            continue

    logger.info(f"Generated {len(sft_records)} SFT pairs from live pipeline.")
    return sft_records


def format_as_chat_jsonl(records: list[dict]) -> list[dict]:
    """Convert raw records into chat-format JSONL (OpenAI messages format)."""
    formatted = []
    for rec in records:
        user_msg = _build_user_prompt(rec)
        assistant_msg = _build_assistant_response(rec)

        if len(user_msg.strip()) < 20 or len(assistant_msg.strip()) < 30:
            continue  # Skip degenerate records

        formatted.append({
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
                {"role": "assistant", "content": assistant_msg},
            ],
            "metadata": {
                "source_id": rec.get("source_id"),
                "candidate_id": rec.get("candidate_id"),
                "score_percentage": rec.get("score_percentage"),
                "generated_at": rec.get("generated_at"),
            }
        })

    return formatted


def main():
    parser = argparse.ArgumentParser(description="Export SFT training data from live recommendation pipeline")
    parser.add_argument("--limit", type=int, default=5000, help="Max training pairs to export")
    parser.add_argument("--min-score", type=int, default=65, help="Minimum score_percentage to include (0-100)")
    parser.add_argument("--output", type=str, default="sft_outfit_pairs.jsonl", help="Output .jsonl file path")
    args = parser.parse_args()

    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in .env")
    client = create_client(url, key)

    # Try DB log first, fallback to live pipeline
    records = fetch_graded_pairs(client, args.limit, args.min_score)
    if not records:
        records = generate_sft_via_pipeline(client, args.limit, args.min_score)

    if not records:
        logger.error("No training pairs generated. Check wardrobe items and pipeline.")
        return

    formatted = format_as_chat_jsonl(records)
    logger.info(f"Formatted {len(formatted)} valid SFT records.")

    output_path = args.output
    with open(output_path, "w") as f:
        for rec in formatted:
            f.write(json.dumps(rec) + "\n")

    logger.info(f"✅ Exported {len(formatted)} SFT pairs → {output_path}")
    logger.info(f"   Ready for: unsloth SFTTrainer / HuggingFace TRL / Axolotl")
    logger.info(f"   Target model: Qwen-2.5-7B-Instruct or Llama-3-8B-Instruct")

    # Print a sample
    if formatted:
        logger.info("\n=== Sample training record ===")
        sample = formatted[0]
        logger.info(f"USER: {sample['messages'][1]['content'][:200]}...")
        logger.info(f"ASSISTANT: {sample['messages'][2]['content'][:300]}...")


if __name__ == "__main__":
    main()
