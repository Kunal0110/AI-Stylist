"""
Wardrobe API Router

Endpoints:
  POST /api/wardrobe/upload
  GET  /api/wardrobe/items
  GET  /api/wardrobe/{item_id}
  GET  /api/wardrobe/{item_id}/status
  GET  /api/wardrobe/jobs/{item_id}
  POST /api/wardrobe/{item_id}/find-similar
  GET  /api/wardrobe/products/{product_id}/tactile
"""

import logging
import uuid
import base64
import os
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, unquote

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request
from pydantic import BaseModel
from worker.recommendation_intent import RecommendationIntentParser
from api.routers._recommendation_observability import (
    create_recommendation_run,
    insert_recommendation_candidates,
    update_recommendation_run,
)
from api.routers._product_display_enrichment import enrich_product_cards
from api.routers._recommendation_presentation import decorate_recommendation_cards

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/wardrobe", tags=["wardrobe"])

SIGNED_URL_TTL_SECONDS = 900
WARDROBE_BUCKET = "wardrobe_private"
MAX_UPLOAD_MB = int(os.getenv("UPLOAD_MAX_MB", "10"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024


class WardrobeItemResponse(BaseModel):
    id: str
    user_id: str
    image_url: str
    status: str
    category: Optional[str]
    job_id: Optional[str] = None
    created_at: str
    upload_type_hint: Optional[str] = None
    recommendation_goal_prompt: Optional[str] = None
    recommendation_intent: Optional[dict] = None


class WardrobeItemDetail(BaseModel):
    id: str
    user_id: str
    image_url: Optional[str] = None
    mask_url: Optional[str] = None
    category: Optional[str] = None
    color: Optional[str] = None
    fit_type: Optional[str] = None
    status: str
    job_id: Optional[str] = None
    landmarks: Optional[dict] = None
    anchor_measurement: Optional[float] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    upload_type_hint: Optional[str] = None
    recommendation_goal_prompt: Optional[str] = None
    recommendation_intent: Optional[dict] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


VALID_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}

MAGIC_NUMBERS = {
    "jpg": b"\xFF\xD8\xFF",
    "jpeg": b"\xFF\xD8\xFF",
    "png": b"\x89PNG\r\n\x1a\n",
    "webp": b"RIFF",
    "heic": b"\x00\x00\x00",
}


def _get_user_id(req: Request) -> str:
    user = getattr(req.state, "user", None)
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user["id"]


def _get_user_gender(req: Request) -> Optional[str]:
    user = getattr(req.state, "user", None) or {}
    metadata = user.get("user_metadata") if isinstance(user, dict) else None
    value = None
    if isinstance(metadata, dict):
        value = metadata.get("gender")
    if not value and isinstance(user, dict):
        value = user.get("gender")
    if not value:
        return None
    s = str(value).strip().lower()
    if s in {"male", "men", "man"}:
        return "male"
    if s in {"female", "women", "woman"}:
        return "female"
    if s == "unisex":
        return "unisex"
    return None


def _extract_storage_path(url: Optional[str], bucket: str) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urlparse(url)
        marker = f"/object/sign/{bucket}/"
        if marker in parsed.path:
            return unquote(parsed.path.split(marker, 1)[1])
        marker_public = f"/object/public/{bucket}/"
        if marker_public in parsed.path:
            return unquote(parsed.path.split(marker_public, 1)[1])
        return None
    except Exception:
        return None


def _refresh_signed_url(supabase, url: Optional[str], bucket: str = WARDROBE_BUCKET) -> Optional[str]:
    path = _extract_storage_path(url, bucket)
    if not path:
        return url
    try:
        resp = supabase.storage.from_(bucket).create_signed_url(path, SIGNED_URL_TTL_SECONDS)
        return resp.get("signedURL") or url
    except Exception:
        return url


def _normalize_status(row: dict) -> str:
    status = row.get("status")
    if status in {"pending", "processing", "analyzed", "completed", "failed", "deleted"}:
        if row.get("landmarks") and status == "completed":
            return "analyzed"
        return status
    if row.get("landmarks"):
        return "analyzed"
    if row.get("mask_url"):
        return "completed"
    return "pending"


def validate_image_header(content: bytes, filename: str) -> bool:
    ext = filename.lower().split(".")[-1] if "." in filename else "jpeg"
    if ext == "jpg":
        ext = "jpeg"
    if ext in ("jpeg", "png"):
        signature = MAGIC_NUMBERS.get(ext)
        if signature and not content.startswith(signature):
            return False
    head = content[:2048].lower()
    if b"<script" in head or b"javascript:" in head:
        return False
    return True


def _delete_storage_url(supabase, url: Optional[str], bucket: str) -> None:
    path = _extract_storage_path(url, bucket)
    if not path:
        return
    try:
        supabase.storage.from_(bucket).remove([path])
    except Exception:
        pass


@router.post("/upload", response_model=WardrobeItemResponse)
async def upload_garment(
    req: Request,
    file: UploadFile = File(...),
    category: Optional[str] = Form(None),
    anchor_measurement: Optional[float] = Form(None),
    upload_type_hint: Optional[str] = Form(None),
    recommendation_goal_prompt: Optional[str] = Form(None),
):
    supabase = req.state.supabase
    if supabase is None:
        raise HTTPException(status_code=500, detail="Supabase client unavailable")
    user_id = _get_user_id(req)

    if file.content_type not in VALID_CONTENT_TYPES:
        raise HTTPException(400, detail=f"Invalid file type. Allowed: {', '.join(sorted(VALID_CONTENT_TYPES))}")

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max upload size is {MAX_UPLOAD_MB}MB.",
        )
    if not validate_image_header(content, file.filename or "upload.jpg"):
        raise HTTPException(400, detail="Security check failed: invalid image content.")

    file_ext = (file.filename.split(".")[-1].lower() if file.filename and "." in file.filename else "jpg")
    file_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    path = f"{user_id}/{file_id}.{file_ext}"

    try:
        supabase.storage.from_(WARDROBE_BUCKET).upload(
            path=path,
            file=content,
            file_options={"content-type": file.content_type},
        )
        signed = supabase.storage.from_(WARDROBE_BUCKET).create_signed_url(path, SIGNED_URL_TTL_SECONDS)
        image_url = signed.get("signedURL")
        if not image_url:
            raise RuntimeError("Failed to generate signed URL")
    except Exception as e:
        logger.error(f"Storage upload failed: {e}")
        raise HTTPException(status_code=500, detail="Upload failed")

    try:
        try:
            supabase.table("jobs").insert({
                "id": job_id,
                "user_id": user_id,
                "task_name": "analyze_garment",
                "task_id": f"queued:{job_id}",
                "status": "queued",
                "progress": 0,
                "idempotency_key": f"wardrobe-upload:{file_id}",
                "created_at": now_iso,
                "updated_at": now_iso,
            }).execute()
        except Exception:
            # Backward-compatible fallback for pre-migration schemas.
            supabase.table("jobs").insert({
                "id": job_id,
                "user_id": user_id,
                "task_name": "analyze_garment",
                "task_id": f"queued:{job_id}",
                "status": "queued",
                "progress": 0,
                "idempotency_key": f"wardrobe-upload:{file_id}",
                "created_at": now_iso,
            }).execute()
    except Exception as e:
        logger.warning(f"Failed to create jobs row (continuing): {e}")

    parsed_intent: Optional[dict] = None
    parser = RecommendationIntentParser(supabase=supabase)
    if category:
        logger.info("Ignoring legacy `category` form field for direct classification; using upload_type_hint + analyzer inference.")
    try:
        parsed_intent = parser.parse(
            goal_prompt=recommendation_goal_prompt,
            upload_type_hint=upload_type_hint or category,
            explicit_target_category=None,
            fallback_source_category=None,
        )
    except Exception:
        parsed_intent = None

    try:
        supabase.table("user_wardrobe").insert({
            "id": file_id,
            "user_id": user_id,
            "image_url": image_url,
            "category": None,
            "anchor_measurement": anchor_measurement,
            "status": "pending",
            "job_id": job_id,
        }).execute()
    except Exception as e:
        logger.error(f"Wardrobe insert failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to create wardrobe item")

    # Best-effort enrichment for schemas that include upload intent columns.
    try:
        extra_update = {}
        normalized_hint = (
            (parsed_intent or {}).get("upload_category")
            or (upload_type_hint.strip().lower() if isinstance(upload_type_hint, str) and upload_type_hint.strip() else None)
        )
        if normalized_hint:
            extra_update["upload_type_hint"] = normalized_hint
        if isinstance(recommendation_goal_prompt, str) and recommendation_goal_prompt.strip():
            extra_update["recommendation_goal_prompt"] = recommendation_goal_prompt.strip()
        if parsed_intent:
            extra_update["recommendation_intent"] = parsed_intent
        if extra_update:
            supabase.table("user_wardrobe").update(extra_update).eq("id", file_id).eq("user_id", user_id).execute()
    except Exception:
        pass

    try:
        from worker.tasks import analyze_garment_task
        task = analyze_garment_task.delay(
            file_id,
            base64.b64encode(content).decode("utf-8"),
            anchor_measurement,
            job_id,
            ((parsed_intent or {}).get("upload_category") or upload_type_hint or category),
        )
        try:
            supabase.table("jobs").update({
                "task_id": task.id,
                "status": "queued",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", job_id).execute()
        except Exception:
            pass
    except Exception as e:
        logger.error(f"Failed to enqueue analyze_garment_task for {file_id}: {e}")
        try:
            supabase.table("jobs").update({
                "status": "failed",
                "error_code": "JOB_QUEUE_FAILED",
                "error_message": str(e)[:500],
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", job_id).execute()
        except Exception:
            pass
        raise HTTPException(status_code=500, detail="Failed to queue analysis job")

    return WardrobeItemResponse(
        id=file_id,
        user_id=user_id,
        image_url=image_url,
        status="pending",
        category=None,
        job_id=job_id,
        created_at=now_iso,
        upload_type_hint=(parsed_intent or {}).get("upload_category") or upload_type_hint,
        recommendation_goal_prompt=recommendation_goal_prompt,
        recommendation_intent=parsed_intent,
    )


@router.get("/items", response_model=dict)
async def list_items(req: Request):
    supabase = req.state.supabase
    user_id = _get_user_id(req)

    try:
        resp = (
            supabase.table("user_wardrobe")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        items = resp.data or []
        # Soft delete support for privacy controls.
        items = [i for i in items if not i.get("deleted_at")]
        for item in items:
            item["image_url"] = _refresh_signed_url(supabase, item.get("image_url"))
            item["mask_url"] = _refresh_signed_url(supabase, item.get("mask_url"))
            item["status"] = _normalize_status(item)
        return {"items": items, "total": len(items)}
    except Exception as e:
        logger.error(f"list_items failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to list wardrobe items")


@router.get("/{item_id}", response_model=WardrobeItemDetail)
async def get_item(item_id: str, req: Request):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    try:
        resp = (
            supabase.table("user_wardrobe")
            .select("*")
            .eq("id", item_id)
            .eq("user_id", user_id)
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(status_code=404, detail="Item not found")

    row = resp.data
    row["image_url"] = _refresh_signed_url(supabase, row.get("image_url"))
    row["mask_url"] = _refresh_signed_url(supabase, row.get("mask_url"))
    row["status"] = _normalize_status(row)
    return WardrobeItemDetail(**row)


@router.get("/{item_id}/status")
async def get_status(item_id: str, req: Request):
    item = await get_item(item_id, req)
    status = item.status
    if not status:
        status = "analyzed" if item.landmarks else ("completed" if item.mask_url else "pending")
    return {
        "id": item.id,
        "status": status,
        "job_id": item.job_id,
        "mask_url": item.mask_url,
        "landmarks": item.landmarks,
        "error_code": item.error_code,
        "error_message": item.error_message,
    }


@router.get("/jobs/{item_id}", tags=["jobs"])
async def get_job_status(item_id: str, req: Request):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    try:
        item = (
            supabase.table("user_wardrobe")
            .select("id,job_id")
            .eq("id", item_id)
            .eq("user_id", user_id)
            .single()
            .execute()
            .data
        )
    except Exception:
        raise HTTPException(status_code=404, detail="Item not found")

    job_id = item.get("job_id")
    if not job_id:
        return {"id": item_id, "status": "pending", "detail": "No job attached"}
    try:
        job = (
            supabase.table("jobs")
            .select("id,task_name,status,progress,error_code,error_message,created_at,started_at,completed_at")
            .eq("id", job_id)
            .single()
            .execute()
            .data
        )
    except Exception:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.delete("/{item_id}")
async def delete_item(item_id: str, req: Request):
    """
    Privacy-safe delete for a wardrobe item and derived artifacts.
    """
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    try:
        row = (
            supabase.table("user_wardrobe")
            .select("id,user_id,image_url,mask_url,job_id")
            .eq("id", item_id)
            .eq("user_id", user_id)
            .single()
            .execute()
            .data
        )
    except Exception:
        raise HTTPException(status_code=404, detail="Item not found")

    _delete_storage_url(supabase, row.get("image_url"), WARDROBE_BUCKET)
    _delete_storage_url(supabase, row.get("mask_url"), WARDROBE_BUCKET)

    # Mark soft-deleted for auditability.
    # Some schemas enforce NOT NULL on image_url, so we try the privacy-first scrub
    # first and fall back to preserving URL columns while still deleting storage
    # objects and hiding the row via deleted_at/status.
    now_iso = datetime.now(timezone.utc).isoformat()
    scrub_update = {
        "deleted_at": now_iso,
        "status": "deleted",
        "image_url": None,
        "mask_url": None,
        "embedding": None,
        "landmarks": None,
        "error_message": None,
    }
    try:
        supabase.table("user_wardrobe").update(scrub_update).eq("id", item_id).eq("user_id", user_id).execute()
    except Exception as e:
        # Backward-compatible fallback for schemas with NOT NULL image_url.
        logger.warning("delete_item scrub update failed, retrying schema-compatible soft delete: %s", e)
        fallback_update = {
            "deleted_at": now_iso,
            "status": "deleted",
            "embedding": None,
            "landmarks": None,
            "error_message": None,
        }
        # Keep URLs if columns are NOT NULL; storage objects were already removed.
        supabase.table("user_wardrobe").update(fallback_update).eq("id", item_id).eq("user_id", user_id).execute()

    if row.get("job_id"):
        try:
            supabase.table("jobs").update({
                "status": "deleted",
                "updated_at": now_iso,
            }).eq("id", row["job_id"]).execute()
        except Exception:
            pass

    return {"deleted": True, "item_id": item_id, "deleted_at": now_iso}


class AspectDistribution(BaseModel):
    positive: int
    negative: int
    neutral: int
    n: int


class TactileDistributionResponse(BaseModel):
    product_id: str
    softness: Optional[AspectDistribution] = None
    fabric: Optional[AspectDistribution] = None
    stretch: Optional[AspectDistribution] = None
    durability: Optional[AspectDistribution] = None
    fit: Optional[AspectDistribution] = None
    sizing: Optional[AspectDistribution] = None
    review_count: int = 0
    model_version: Optional[str] = None
    computed_at: Optional[str] = None
    is_reliable: bool = False


@router.get("/products/{product_id}/tactile", response_model=TactileDistributionResponse)
async def get_tactile_distribution(product_id: str, req: Request):
    supabase = req.state.supabase
    _get_user_id(req)
    try:
        result = (
            supabase
            .table("confidence_facts")
            .select("tactile_distribution, product_id")
            .eq("product_id", product_id)
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(status_code=404, detail="No tactile data for this product.")

    if not result.data or not result.data.get("tactile_distribution"):
        raise HTTPException(status_code=404, detail="No tactile data for this product.")

    dist = result.data["tactile_distribution"]
    review_count = dist.get("review_count", 0)

    def parse_aspect(key: str) -> Optional[AspectDistribution]:
        a = dist.get(key)
        if not a or a.get("n", 0) == 0:
            return None
        return AspectDistribution(**{k: a.get(k, 0) for k in ("positive", "negative", "neutral", "n")})

    return TactileDistributionResponse(
        product_id=product_id,
        softness=parse_aspect("softness"),
        fabric=parse_aspect("fabric"),
        stretch=parse_aspect("stretch"),
        durability=parse_aspect("durability"),
        fit=parse_aspect("fit"),
        sizing=parse_aspect("sizing"),
        review_count=review_count,
        model_version=dist.get("model_version"),
        computed_at=dist.get("computed_at"),
        is_reliable=review_count >= 20,
    )


class FindSimilarRequest(BaseModel):
    limit: int = 10
    color: Optional[str] = None
    max_price: Optional[float] = None
    fit_type: Optional[str] = None
    target_category: Optional[str] = None
    use_live_web: bool = True
    occasion: Optional[str] = None
    recommendation_goal_prompt: Optional[str] = None
    upload_type_hint: Optional[str] = None


class ReasonResponse(BaseModel):
    type: str
    evidence: str


class RecommendationResponse(BaseModel):
    product_id: str
    source_id: str
    name: str
    brand: str
    category: str
    gender: Optional[str] = None
    color: Optional[str] = None
    price: Optional[float] = None
    image_url: Optional[str] = None
    similarity_score: float
    rerank_score: float
    source_type: str = "catalog"
    buy_url: Optional[str] = None
    fit_note: Optional[str] = None
    style_tags: list[str] = []
    occasion_tags: list[str] = []
    stylist_explanation: Optional[str] = None
    match_score: Optional[float] = None
    confidence_summary: Optional[dict] = None
    review_summary: Optional[dict] = None
    availability_summary: Optional[dict] = None
    price_change_summary: Optional[dict] = None
    confidence_dimensions: Optional[dict] = None
    compatibility: Optional[dict] = None
    size_guidance: Optional[dict] = None
    reasons: list[ReasonResponse]


class FindSimilarResponse(BaseModel):
    item_id: str
    results: list[RecommendationResponse]
    total: int
    applied_intent: Optional[dict] = None


@router.post("/{item_id}/find-similar", response_model=FindSimilarResponse)
async def find_similar(item_id: str, body: FindSimilarRequest, req: Request):
    from worker.recommender import Recommender, SimilarityFilters

    supabase = req.state.supabase
    user_id = _get_user_id(req)

    ownership = (
        supabase.table("user_wardrobe")
        .select("*")
        .eq("id", item_id)
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    if not ownership.data:
        raise HTTPException(status_code=404, detail="Wardrobe item not found.")

    source_row = (ownership.data or [{}])[0]
    applied_intent = None
    parser = None
    try:
        parser = RecommendationIntentParser(supabase=supabase)
        applied_intent = parser.parse(
            goal_prompt=body.recommendation_goal_prompt or source_row.get("recommendation_goal_prompt"),
            upload_type_hint=body.upload_type_hint or source_row.get("upload_type_hint"),
            explicit_target_category=body.target_category,
            fallback_source_category=source_row.get("category"),
        )
    except Exception:
        applied_intent = None

    final_occasion = body.occasion or ((applied_intent or {}).get("occasion"))
    user_gender = _get_user_gender(req)
    user_gender_scope = [user_gender, "unisex"] if user_gender in {"male", "female"} else ([user_gender] if user_gender else [])
    intent_model = getattr(parser, "model", None) if parser else None
    if body.recommendation_goal_prompt and applied_intent and applied_intent.get("needs_clarification") and not (body.target_category or (applied_intent or {}).get("target_category")):
        create_recommendation_run(
            supabase,
            user_id=user_id,
            flow="wardrobe_find_similar",
            status="clarification_required",
            base_wardrobe_item_id=item_id,
            base_item_category=source_row.get("category"),
            requested_prompt=body.recommendation_goal_prompt,
            parsed_intent=applied_intent,
            user_gender_scope=user_gender_scope,
            occasion=final_occasion,
            max_price=(applied_intent or {}).get("max_price"),
            compatibility_mode=bool(body.target_category),
            strict_gender=True,
            strict_category=bool(body.target_category),
            retrieval_metadata={"reason": "ambiguous_intent"},
            intent_model=intent_model,
        )
        return FindSimilarResponse(
            item_id=item_id,
            results=[],
            total=0,
            applied_intent={
                "target_category": None,
                "color": (applied_intent or {}).get("color"),
                "fit_type": (applied_intent or {}).get("fit_type"),
                "max_price": (applied_intent or {}).get("max_price"),
                "occasion": final_occasion,
                "query_text": (applied_intent or {}).get("query_text"),
                "source": (applied_intent or {}).get("source"),
                "confidence": (applied_intent or {}).get("confidence"),
                "upload_category": (applied_intent or {}).get("upload_category"),
                "needs_clarification": True,
                "ambiguity_reason": (applied_intent or {}).get("ambiguity_reason"),
                "clarification_question": (applied_intent or {}).get("clarification_question"),
                "clarification_candidates": (applied_intent or {}).get("clarification_candidates") or [],
            },
        )
    rec = Recommender(supabase, user_id=user_id)
    filters = SimilarityFilters(
        color=body.color or ((applied_intent or {}).get("color")),
        max_price=body.max_price or ((applied_intent or {}).get("max_price")),
        fit_type=body.fit_type or ((applied_intent or {}).get("fit_type")),
        category=body.target_category or ((applied_intent or {}).get("target_category")),
        use_live_web=body.use_live_web,
        user_gender=user_gender,
        intent_query=(applied_intent or {}).get("query_text"),
        occasion=final_occasion,
        strict_gender=True,
        strict_category=bool(body.target_category or ((applied_intent or {}).get("target_category"))),
        compatibility_mode=bool(body.target_category or ((applied_intent or {}).get("target_category"))),
        style_goal=body.recommendation_goal_prompt or (applied_intent or {}).get("query_text"),
    )
    run_id = create_recommendation_run(
        supabase,
        user_id=user_id,
        flow="wardrobe_find_similar",
        status="started",
        base_wardrobe_item_id=item_id,
        base_item_category=source_row.get("category"),
        requested_prompt=body.recommendation_goal_prompt or source_row.get("recommendation_goal_prompt"),
        parsed_intent=applied_intent,
        user_gender_scope=user_gender_scope,
        target_category=filters.category,
        occasion=final_occasion,
        max_price=filters.max_price,
        compatibility_mode=filters.compatibility_mode,
        strict_gender=filters.strict_gender,
        strict_category=filters.strict_category,
        retrieval_metadata={"use_live_web": bool(body.use_live_web)},
        ranker_version="recommender_v2_compatibility",
        intent_model=intent_model,
    )

    try:
        raw_results = rec.find_similar(item_id, limit=body.limit, filters=filters)
    except Exception as e:
        update_recommendation_run(supabase, run_id, status="failed", error_message=str(e)[:500])
        logger.error(f"find_similar failed for item {item_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Recommendation engine error: {str(e)}")
    trace = rec.get_last_trace()

    if not raw_results:
        update_recommendation_run(
            supabase,
            run_id,
            status="completed",
            retrieval_metadata={"use_live_web": bool(body.use_live_web), "counts": trace.get("counts") or {}, "returned_count": 0},
        )
        raise HTTPException(status_code=404, detail="No similar products found. Ensure the item has been analyzed.")

    # Post-ranking LLM reasoner: explanation-only, does not affect ordering/scores.
    try:
        from worker.llm_reasoner import LLMStylistReasoner
        reasoner = LLMStylistReasoner()
        source_context = rec.get_source_context(item_id)
        reasoner.enrich_explanations(source_context, raw_results, occasion=final_occasion)
    except Exception as e:
        logger.warning(f"Stylist reasoner skipped: {e}")

    results_payload = [
            RecommendationResponse(
                product_id=r.product_id,
                source_id=r.source_id,
                name=r.name,
                brand=r.brand,
                category=r.category,
                gender=r.gender,
                color=r.color,
                price=r.price,
                image_url=r.image_url,
                similarity_score=r.similarity_score,
                rerank_score=r.rerank_score,
                source_type=r.source_type,
                buy_url=r.buy_url,
                fit_note=r.fit_note,
                style_tags=r.style_tags,
                occasion_tags=r.occasion_tags,
                stylist_explanation=r.stylist_explanation,
                match_score=max(0.0, min(1.0, float(r.rerank_score or 0.0) * 1.8)) if r.rerank_score is not None else max(0.0, min(1.0, float(r.similarity_score or 0.0))),
                confidence_dimensions=r.confidence_dimensions or {},
                compatibility=r.compatibility or {},
                reasons=[ReasonResponse(type=x["type"], evidence=x["evidence"]) for x in [rr.to_dict() for rr in r.reasons]],
            )
            for r in raw_results
        ]
    try:
        enriched_rows = enrich_product_cards(supabase, [x.model_dump() for x in results_payload], user_id=user_id)
        enriched_rows = decorate_recommendation_cards(enriched_rows)
        results_payload = [RecommendationResponse(**row) for row in enriched_rows]
    except Exception:
        pass

    if run_id:
        final_reason_map = {
            (r.product_id, r.source_id): [rr.to_dict() for rr in r.reasons]
            for r in raw_results
        }
        trace_rows = []
        for row in (trace.get("retrieved") or []):
            trace_rows.append({**row, "stage": "retrieved"})
        for row in (trace.get("rejected") or []):
            trace_rows.append({**row, "stage": row.get("stage") or "filtered_out"})
        for rank, row in enumerate((trace.get("final") or []), start=1):
            trace_rows.append({
                **row,
                "stage": "final",
                "candidate_rank": rank,
                "reasons": final_reason_map.get((row.get("product_id"), row.get("source_id")), []),
            })
        insert_recommendation_candidates(supabase, run_id=run_id, user_id=user_id, rows=trace_rows)
        update_recommendation_run(
            supabase,
            run_id,
            status="completed",
            retrieval_metadata={
                "use_live_web": bool(body.use_live_web),
                "counts": trace.get("counts") or {},
                "returned_count": len(results_payload),
            },
        )

    return FindSimilarResponse(
        item_id=item_id,
        results=results_payload,
        total=len(results_payload),
        applied_intent={
            "target_category": filters.category,
            "color": filters.color,
            "fit_type": filters.fit_type,
            "max_price": filters.max_price,
            "occasion": final_occasion,
            "query_text": filters.intent_query,
            "source": (applied_intent or {}).get("source"),
            "confidence": (applied_intent or {}).get("confidence"),
            "upload_category": (applied_intent or {}).get("upload_category"),
            "needs_clarification": (applied_intent or {}).get("needs_clarification"),
            "ambiguity_reason": (applied_intent or {}).get("ambiguity_reason"),
            "clarification_question": (applied_intent or {}).get("clarification_question"),
            "clarification_candidates": (applied_intent or {}).get("clarification_candidates") or [],
        } if applied_intent else None,
    )
