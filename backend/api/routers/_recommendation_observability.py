from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_recommendation_run(
    supabase,
    *,
    user_id: str,
    flow: str,
    status: str = "completed",
    base_wardrobe_item_id: Optional[str] = None,
    base_product_id: Optional[str] = None,
    base_item_category: Optional[str] = None,
    requested_prompt: Optional[str] = None,
    parsed_intent: Optional[dict[str, Any]] = None,
    user_gender_scope: Optional[list[str]] = None,
    target_category: Optional[str] = None,
    occasion: Optional[str] = None,
    max_price: Optional[float] = None,
    compatibility_mode: bool = False,
    strict_gender: bool = False,
    strict_category: bool = False,
    retrieval_metadata: Optional[dict[str, Any]] = None,
    ranker_version: Optional[str] = None,
    intent_model: Optional[str] = None,
    intent_model_version: Optional[str] = None,
    error_message: Optional[str] = None,
) -> Optional[str]:
    run_id = str(uuid.uuid4())
    payload = {
        "id": run_id,
        "user_id": user_id,
        "flow": flow,
        "status": status,
        "base_wardrobe_item_id": base_wardrobe_item_id,
        "base_product_id": base_product_id,
        "base_item_category": base_item_category,
        "requested_prompt": requested_prompt,
        "parsed_intent": parsed_intent or {},
        "user_gender_scope": user_gender_scope or [],
        "target_category": target_category,
        "occasion": occasion,
        "max_price": max_price,
        "compatibility_mode": compatibility_mode,
        "strict_gender": strict_gender,
        "strict_category": strict_category,
        "retrieval_metadata": retrieval_metadata or {},
        "ranker_version": ranker_version,
        "intent_model": intent_model,
        "intent_model_version": intent_model_version,
        "error_message": error_message,
        "created_at": _utcnow_iso(),
        "completed_at": _utcnow_iso() if status in {"completed", "failed", "clarification_required"} else None,
    }
    try:
        supabase.table("recommendation_runs").insert(payload).execute()
        return run_id
    except Exception as e:
        logger.info("recommendation_runs insert skipped: %s", e)
        return None


def update_recommendation_run(
    supabase,
    run_id: Optional[str],
    *,
    status: Optional[str] = None,
    error_message: Optional[str] = None,
    retrieval_metadata: Optional[dict[str, Any]] = None,
) -> None:
    if not run_id:
        return
    payload: dict[str, Any] = {}
    if status is not None:
        payload["status"] = status
        if status in {"completed", "failed", "clarification_required"}:
            payload["completed_at"] = _utcnow_iso()
    if error_message is not None:
        payload["error_message"] = error_message
    if retrieval_metadata is not None:
        payload["retrieval_metadata"] = retrieval_metadata
    if not payload:
        return
    try:
        supabase.table("recommendation_runs").update(payload).eq("id", run_id).execute()
    except Exception as e:
        logger.info("recommendation_runs update skipped: %s", e)


def insert_recommendation_candidates(
    supabase,
    *,
    run_id: Optional[str],
    user_id: str,
    rows: list[dict[str, Any]],
) -> None:
    if not run_id or not rows:
        return
    payloads: list[dict[str, Any]] = []
    now_iso = _utcnow_iso()
    for idx, row in enumerate(rows):
        payloads.append({
            "id": str(uuid.uuid4()),
            "run_id": run_id,
            "user_id": user_id,
            "stage": row.get("stage") or "retrieved",
            "candidate_rank": row.get("candidate_rank", idx + 1),
            "product_id": row.get("product_id"),
            "source_id": row.get("source_id"),
            "source_type": row.get("source_type"),
            "source_url": row.get("source_url"),
            "candidate_name": row.get("name") or row.get("candidate_name"),
            "candidate_brand": row.get("brand") or row.get("candidate_brand"),
            "candidate_category": row.get("category") or row.get("candidate_category"),
            "candidate_gender": row.get("gender") or row.get("candidate_gender"),
            "filtered_out": bool(row.get("filtered_out")),
            "rejection_reasons": row.get("rejection_reasons") or [],
            "score_total": row.get("rerank_score") if row.get("rerank_score") is not None else row.get("score_total"),
            "score_breakdown": row.get("score_breakdown") or {},
            "reasons": row.get("reasons") or [],
            "metadata": row.get("metadata") or {},
            "created_at": now_iso,
        })
    try:
        # Keep batches small to avoid payload limits.
        for i in range(0, len(payloads), 200):
            supabase.table("recommendation_candidates").insert(payloads[i:i + 200]).execute()
    except Exception as e:
        logger.info("recommendation_candidates insert skipped: %s", e)

