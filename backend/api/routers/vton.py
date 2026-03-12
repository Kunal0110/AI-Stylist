"""
Sprint 9: VTON API Router

Endpoints:
  POST /api/vton/request          — Submit a try-on job
  GET  /api/vton/{run_id}         — Poll job status
  POST /api/vton/webhook          — Provider callback (idempotent)
  GET  /api/vton/credits          — User credit balance

Feature-flagged: disabled in production until 1k users.
Set env var VTON_ENABLED=true to activate.
"""

import logging
import os
import uuid
import json
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Header
from pydantic import BaseModel

from worker.credit_manager import CreditManager, InsufficientCreditsError, DailyCapExceededError
from worker.vton_service import make_idempotency_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/vton", tags=["vton"])

# ─── Feature flag ──────────────────────────────────────────────────────────────
VTON_ENABLED = os.getenv("VTON_ENABLED", "false").lower() == "true"


def _require_vton_enabled():
    if not VTON_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Virtual Try-On is not yet available. Coming soon!",
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ─── Request/Response Models ──────────────────────────────────────────────────

class VTONRequest(BaseModel):
    wardrobe_item_id: str           # UUID of the garment from user_wardrobe
    person_image_url: str           # User-uploaded photo (stored in Supabase)
    idempotency_key: Optional[str] = None  # Client-supplied; auto-generated if omitted


class VTONStatusResponse(BaseModel):
    run_id: str
    status: str                     # queued | processing | completed | failed
    credits_remaining: int
    result_image_url: Optional[str] = None
    error_message: Optional[str] = None
    provider: Optional[str] = None
    created_at: Optional[str] = None
    completed_at: Optional[str] = None


class CreditsResponse(BaseModel):
    user_id: str
    credits: int
    daily_runs_today: int
    daily_cap: int


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/credits", response_model=CreditsResponse)
async def get_credits(req: Request):
    """Return user's current credit balance and daily usage."""
    _require_vton_enabled()
    user_id = _get_user_id(req)
    supabase = req.state.supabase

    cm = CreditManager(supabase)
    return CreditsResponse(
        user_id=user_id,
        credits=cm.get_balance(user_id),
        daily_runs_today=cm.get_daily_usage(user_id),
        daily_cap=10,
    )


@router.post("/request", response_model=VTONStatusResponse)
async def request_vton(body: VTONRequest, req: Request):
    """
    Submit a Virtual Try-On job.

    - Validates credits and daily cap (returns 402 if insufficient)
    - Deduplicates via idempotency_key
    - Runs VTON async in background
    - Returns run_id for polling
    """
    _require_vton_enabled()
    user_id = _get_user_id(req)
    supabase = req.state.supabase

    cm = CreditManager(supabase)

    # 1. Validate eligibility (raises 402 / 429 as needed)
    try:
        cm.check_and_reserve(user_id)
    except InsufficientCreditsError as e:
        raise HTTPException(status_code=402, detail=str(e))
    except DailyCapExceededError as e:
        raise HTTPException(status_code=429, detail=str(e))

    # 2. Fetch garment image URL from wardrobe item
    garment_url = _get_garment_url(supabase, body.wardrobe_item_id, user_id)

    # 3. Build idempotency key
    idem_key = body.idempotency_key or make_idempotency_key(
        user_id, garment_url, body.person_image_url
    )

    # 4. Check for existing run with this idempotency_key
    existing = _find_existing_run(supabase, idem_key)
    if existing:
        logger.info(f"Returning existing VTON run for idempotency_key={idem_key[:8]}")
        balance = cm.get_balance(user_id)
        return _run_to_response(existing, balance)

    # 5. Create run record
    run_id = str(uuid.uuid4())
    _create_run(supabase, run_id, user_id, body.wardrobe_item_id, garment_url,
                body.person_image_url, idem_key)

    # 6. Deduct credit
    balance = cm.deduct(user_id)

    # 7. Kick off durable worker processing
    from worker.tasks import run_vton_task
    run_vton_task.delay(user_id, run_id, garment_url, body.person_image_url)

    logger.info(f"VTON job queued: run_id={run_id}, user={user_id[:8]}")
    return VTONStatusResponse(
        run_id=run_id,
        status="queued",
        credits_remaining=balance,
        created_at=_now(),
    )


@router.get("/{run_id}", response_model=VTONStatusResponse)
async def get_vton_status(run_id: str, req: Request):
    """Poll the status of a VTON run."""
    _require_vton_enabled()
    user_id = _get_user_id(req)
    supabase = req.state.supabase

    try:
        result = (
            supabase.table("vton_runs")
            .select("*")
            .eq("id", run_id)
            .eq("user_id", user_id)   # ownership check
            .single()
            .execute()
        )
    except Exception:
        raise HTTPException(status_code=404, detail="VTON run not found.")

    balance = CreditManager(supabase).get_balance(user_id)
    return _run_to_response(result.data, balance)


@router.post("/webhook")
async def vton_webhook(
    req: Request,
    x_webhook_secret: Optional[str] = Header(None),
    x_webhook_signature: Optional[str] = Header(None),
    x_replicate_signature: Optional[str] = Header(None),
):
    """
    Webhook callback from Replicate (idempotent).
    Validates secret, updates run status, triggers cleanup.
    """
    expected_secret = os.getenv("REPLICATE_WEBHOOK_SECRET", "").strip()
    raw_body = await req.body()
    payload_hash = hashlib.sha256(raw_body).hexdigest()
    signature_ok = _validate_webhook_signature(
        raw_body=raw_body,
        expected_secret=expected_secret,
        legacy_secret_header=x_webhook_secret,
        signature_header=(x_replicate_signature or x_webhook_signature),
    )
    if expected_secret and not signature_ok:
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    run_id = payload.get("id")
    status = payload.get("status")
    output = payload.get("output")

    if not run_id:
        raise HTTPException(status_code=400, detail="Missing run id in webhook payload.")

    supabase = req.state.supabase

    # Idempotent webhook event insert.
    try:
        supabase.table("vton_webhook_events").insert({
            "provider": "replicate",
            "provider_job_id": run_id,
            "status": status,
            "signature_valid": signature_ok,
            "payload_hash": payload_hash,
            "payload": payload,
            "received_at": _now(),
        }).execute()
    except Exception:
        # Duplicate webhook payload (or table not present yet) should not fail callback.
        pass

    # Resolve target run via provider_job_id first, then local run id fallback.
    target_row = None
    try:
        target_row = (
            supabase.table("vton_runs")
            .select("id,created_at,provider_cost_usd")
            .eq("provider_job_id", run_id)
            .limit(1)
            .execute()
            .data
        )
    except Exception:
        target_row = None
    if not target_row:
        try:
            target_row = (
                supabase.table("vton_runs")
                .select("id,created_at,provider_cost_usd")
                .eq("id", run_id)
                .limit(1)
                .execute()
                .data
            )
        except Exception:
            target_row = None

    run_local_id = (target_row or [{}])[0].get("id") if target_row else None
    latency_ms = _latency_ms((target_row or [{}])[0].get("created_at")) if target_row else None

    if status == "succeeded" and output:
        result_url = output[0] if isinstance(output, list) else output
        update_payload = {
            "status": "completed",
            "result_image_url": result_url,
            "completed_at": _now(),
            "provider_job_id": run_id,
            "webhook_received_at": _now(),
        }
        if latency_ms is not None:
            update_payload["latency_ms"] = latency_ms
        q = supabase.table("vton_runs").update(update_payload)
        if run_local_id:
            q = q.eq("id", run_local_id)
        else:
            q = q.eq("provider_job_id", run_id)
        q.execute()
    elif status == "failed":
        error = payload.get("error", "Unknown Replicate error")
        update_payload = {
            "status": "failed",
            "failed_at": _now(),
            "error_message": error,
            "webhook_received_at": _now(),
        }
        if latency_ms is not None:
            update_payload["latency_ms"] = latency_ms
        q = supabase.table("vton_runs").update(update_payload)
        if run_local_id:
            q = q.eq("id", run_local_id)
        else:
            q = q.eq("provider_job_id", run_id)
        q.execute()

    return {"ok": True, "idempotency_key": payload_hash}


# ─── Helpers ───────────────────────────────────────────────────────────────────

def _get_user_id(req: Request) -> str:
    """Extract authenticated user_id from request state."""
    user = getattr(req.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user["id"]


def _get_garment_url(supabase, wardrobe_item_id: str, user_id: str) -> str:
    try:
        result = (
            supabase.table("user_wardrobe")
            .select("mask_url, image_url")
            .eq("id", wardrobe_item_id)
            .eq("user_id", user_id)
            .single()
            .execute()
        )
        data = result.data
        url = data.get("mask_url") or data.get("image_url")
        if not url:
            raise ValueError("No image URL found.")
        return url
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Wardrobe item not found: {e}")


def _find_existing_run(supabase, idempotency_key: str) -> Optional[dict]:
    try:
        result = (
            supabase.table("vton_runs")
            .select("*")
            .eq("idempotency_key", idempotency_key)
            .single()
            .execute()
        )
        return result.data
    except Exception:
        return None


def _create_run(supabase, run_id, user_id, wardrobe_item_id, garment_url, person_url, idem_key):
    supabase.table("vton_runs").insert({
        "id": run_id,
        "user_id": user_id,
        "wardrobe_item_id": wardrobe_item_id,
        "idempotency_key": idem_key,
        "status": "queued",
        "garment_image_url": garment_url,
        "person_image_url": person_url,
        "credits_used": 1,
    }).execute()


def _run_to_response(row: dict, balance: int) -> VTONStatusResponse:
    return VTONStatusResponse(
        run_id=row["id"],
        status=row["status"],
        credits_remaining=balance,
        result_image_url=row.get("result_image_url"),
        error_message=row.get("error_message"),
        provider=row.get("provider"),
        created_at=row.get("created_at"),
        completed_at=row.get("completed_at"),
    )


def _validate_webhook_signature(
    *,
    raw_body: bytes,
    expected_secret: str,
    legacy_secret_header: Optional[str],
    signature_header: Optional[str],
) -> bool:
    """
    Supports:
    - legacy header secret (x-webhook-secret)
    - HMAC signature style: `sha256=<hex>`
    """
    if not expected_secret:
        return True
    if legacy_secret_header and legacy_secret_header == expected_secret:
        return True
    if not signature_header:
        return False
    sig = signature_header.strip()
    if sig.startswith("sha256="):
        sig = sig.split("=", 1)[1]
    digest = hmac.new(expected_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, digest)


def _latency_ms(created_at: Optional[str]) -> Optional[int]:
    if not created_at:
        return None
    try:
        start = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        return int((datetime.now(timezone.utc) - start).total_seconds() * 1000)
    except Exception:
        return None
