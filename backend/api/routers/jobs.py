"""
Background jobs contract.

Endpoints:
  GET /api/jobs/{job_id}
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class JobStatusResponse(BaseModel):
    id: str
    task_name: str
    task_id: Optional[str] = None
    status: str
    progress: int = 0
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    result: Optional[dict] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


def _require_user(req: Request) -> str:
    user = getattr(req.state, "user", None)
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Authentication required")
    return user["id"]


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job(job_id: str, req: Request):
    user_id = _require_user(req)
    supabase = req.state.supabase

    try:
        try:
            result = (
                supabase.table("jobs")
                .select("id,task_name,task_id,status,progress,error_code,error_message,result,created_at,started_at,completed_at,user_id")
                .eq("id", job_id)
                .single()
                .execute()
            )
            row = result.data
        except Exception:
            # Backward-compatible fallback for pre-migration schemas.
            result = (
                supabase.table("jobs")
                .select("id,task_name,task_id,status,progress,result,created_at,started_at,completed_at,user_id")
                .eq("id", job_id)
                .single()
                .execute()
            )
            row = result.data
    except Exception:
        raise HTTPException(status_code=404, detail="Job not found")

    if row.get("user_id") and row.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Job not found")

    return JobStatusResponse(
        id=row["id"],
        task_name=row.get("task_name") or "job",
        task_id=row.get("task_id"),
        status=row.get("status") or "queued",
        progress=int(row.get("progress") or 0),
        error_code=row.get("error_code"),
        error_message=row.get("error_message"),
        result=row.get("result") if isinstance(row.get("result"), dict) else None,
        created_at=row.get("created_at"),
        started_at=row.get("started_at"),
        completed_at=row.get("completed_at"),
    )
