"""
Sprint 10: GDPR & Privacy Compliance Router

Endpoints:
  GET  /api/privacy/export-data    — GDPR Article 20 data portability export
  POST /api/privacy/delete-account — GDPR Article 17 right to erasure
  GET  /api/privacy/policy-url     — Returns the privacy policy URL

All endpoints require authentication.
"""

import logging
import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, unquote

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/privacy", tags=["privacy"])

PRIVACY_POLICY_URL = os.getenv(
    "PRIVACY_POLICY_URL",
    "https://aistylist.app/privacy"        # Update with real URL before launch
)


# ─── Models ───────────────────────────────────────────────────────────────────

class DataExportResponse(BaseModel):
    user_id: str
    exported_at: str
    measurements: list[dict]
    wardrobe_items: list[dict]
    fit_feedback: list[dict]
    vton_run_count: int     # count only, no image URLs (privacy)
    credits: dict


class DeleteAccountRequest(BaseModel):
    confirm: bool           # Must be True


class DeleteAccountResponse(BaseModel):
    user_id: str
    deleted_at: str
    message: str


class ExportRequestResponse(BaseModel):
    id: str
    user_id: str
    status: str
    requested_at: str


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/policy-url")
async def get_policy_url():
    """Returns the live privacy policy URL (used in App Store compliance)."""
    return {"url": PRIVACY_POLICY_URL}


@router.get("/export-data", response_model=DataExportResponse)
async def export_user_data(req: Request):
    """
    GDPR Article 20: Data portability export.
    Returns all user-owned data as structured JSON.
    Does NOT include raw review text (never stored with user identity).
    """
    user_id = _get_user_id(req)
    supabase = req.state.supabase

    # Fetch all user data in parallel-ish fashion
    measurements = _fetch(supabase, "user_measurements",
                          "height,weight,chest,waist,hips,inseam,shoulder_width,source,created_at",
                          user_id)
    wardrobe = _fetch(supabase, "user_wardrobe",
                      "id,image_url,category,color,fit_type,status,created_at",
                      user_id)
    fit_feedback = _fetch(supabase, "user_fit_feedback",
                          "product_id,recommended_size,actual_fit,created_at",
                          user_id)
    vton_count = _count(supabase, "vton_runs", user_id)
    credits = _fetch_one(supabase, "user_credits", "credits,total_spent_credits", user_id)

    logger.info(f"GDPR export requested by user {user_id[:8]}")

    return DataExportResponse(
        user_id=user_id,
        exported_at=datetime.now(timezone.utc).isoformat(),
        measurements=measurements,
        wardrobe_items=[
            {k: v for k, v in item.items() if k != "embedding"}  # strip vectors
            for item in wardrobe
        ],
        fit_feedback=fit_feedback,
        vton_run_count=vton_count,
        credits=credits or {"credits": 0, "total_spent_credits": 0},
    )


@router.post("/delete-account", response_model=DeleteAccountResponse)
async def delete_account(body: DeleteAccountRequest, req: Request):
    """
    GDPR Article 17: Right to erasure.
    Deletes the user's Supabase Auth account — all user_* tables cascade automatically
    via ON DELETE CASCADE foreign keys.

    ⚠️  This is IRREVERSIBLE. The client MUST send confirm: true.
    """
    if not body.confirm:
        raise HTTPException(
            status_code=400,
            detail="Set confirm: true to permanently delete your account."
        )

    user_id = _get_user_id(req)
    supabase = req.state.supabase

    try:
        # Delete the user from Supabase Auth (cascades to all user_* tables)
        supabase.auth.admin.delete_user(user_id)
        logger.info(f"Account deleted: user_id={user_id[:8]}")
    except Exception as e:
        logger.error(f"Failed to delete account {user_id[:8]}: {e}")
        raise HTTPException(status_code=500, detail="Account deletion failed. Contact support.")

    return DeleteAccountResponse(
        user_id=user_id,
        deleted_at=datetime.now(timezone.utc).isoformat(),
        message="Your account and all associated data have been permanently deleted."
    )


@router.post("/export-request", response_model=ExportRequestResponse)
async def create_export_request(req: Request):
    """
    Lightweight placeholder for asynchronous GDPR export jobs.
    """
    user_id = _get_user_id(req)
    supabase = req.state.supabase
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        result = (
            supabase.table("data_export_requests")
            .insert({
                "user_id": user_id,
                "status": "pending",
                "requested_at": now_iso,
                "metadata": {"source": "api/privacy/export-request"},
            })
            .execute()
        )
        row = (result.data or [{}])[0]
    except Exception as e:
        logger.error(f"Failed to create export request: {e}")
        raise HTTPException(status_code=500, detail="Could not create export request.")

    return ExportRequestResponse(
        id=row.get("id", ""),
        user_id=user_id,
        status=row.get("status", "pending"),
        requested_at=row.get("requested_at", now_iso),
    )


@router.delete("/body-photo")
async def delete_body_photo(req: Request):
    """
    User-facing privacy control: delete uploaded body photos immediately.
    """
    user_id = _get_user_id(req)
    supabase = req.state.supabase

    rows = _fetch(supabase, "user_measurements", "id,photo_url", user_id)
    deleted = 0
    for row in rows:
        photo_url = row.get("photo_url")
        path = _extract_storage_path(photo_url, "body_private")
        if path:
            try:
                supabase.storage.from_("body_private").remove([path])
            except Exception:
                pass
        try:
            supabase.table("user_measurements").update({"photo_url": None}).eq("id", row["id"]).eq("user_id", user_id).execute()
            deleted += 1
        except Exception:
            continue

    return {"deleted": True, "records_updated": deleted}


@router.delete("/wardrobe/{item_id}")
async def delete_wardrobe_item(item_id: str, req: Request):
    """
    Privacy-safe delete endpoint for a single wardrobe row (mirrors wardrobe router).
    """
    user_id = _get_user_id(req)
    supabase = req.state.supabase
    try:
        row = (
            supabase.table("user_wardrobe")
            .select("id,image_url,mask_url")
            .eq("id", item_id)
            .eq("user_id", user_id)
            .single()
            .execute()
            .data
        )
    except Exception:
        raise HTTPException(status_code=404, detail="Wardrobe item not found.")

    for field in ("image_url", "mask_url"):
        path = _extract_storage_path(row.get(field), "wardrobe_private")
        if path:
            try:
                supabase.storage.from_("wardrobe_private").remove([path])
            except Exception:
                pass

    deleted_at = datetime.now(timezone.utc).isoformat()
    supabase.table("user_wardrobe").update({
        "deleted_at": deleted_at,
        "status": "deleted",
        "image_url": None,
        "mask_url": None,
        "embedding": None,
        "landmarks": None,
        "error_message": None,
    }).eq("id", item_id).eq("user_id", user_id).execute()
    return {"deleted": True, "item_id": item_id, "deleted_at": deleted_at}


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _get_user_id(req: Request) -> str:
    user = getattr(req.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user["id"]


def _fetch(supabase, table: str, columns: str, user_id: str) -> list[dict]:
    try:
        result = supabase.table(table).select(columns).eq("user_id", user_id).execute()
        return result.data or []
    except Exception as e:
        logger.warning(f"GDPR export: failed to fetch {table}: {e}")
        return []


def _fetch_one(supabase, table: str, columns: str, user_id: str) -> dict | None:
    try:
        result = supabase.table(table).select(columns).eq("user_id", user_id).single().execute()
        return result.data
    except Exception:
        return None


def _count(supabase, table: str, user_id: str) -> int:
    try:
        result = supabase.table(table).select("id", count="exact").eq("user_id", user_id).execute()
        return result.count or 0
    except Exception:
        return 0


def _extract_storage_path(url: str | None, bucket: str) -> str | None:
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
