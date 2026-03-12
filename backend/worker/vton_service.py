"""
Sprint 9: VTON Service

Virtual Try-On using:
  PRIMARY:  HuggingFace Spaces (IDM-VTON or OOTDiffusion) — FREE
  FALLBACK: Replicate (IDM-VTON) — ~$0.05/run

Architecture:
  - Async: Submits job → returns run_id immediately
  - Polling: Client polls GET /api/vton/{run_id} for status
  - Storage: Results saved to Supabase `tryon_private` bucket
"""

import os
import uuid
import hashlib
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

# ─── Cost constants ────────────────────────────────────────────────────────────
HF_COST_USD = 0.0          # Free via HuggingFace Spaces
REPLICATE_COST_USD = 0.05  # Estimated per run

# ─── HuggingFace Spaces config ────────────────────────────────────────────────
HF_SPACE = "yisol/IDM-VTON"   # Primary free space
HF_FALLBACK_SPACE = "levihsu/OOTDiffusion"

# ─── Replicate config ─────────────────────────────────────────────────────────
REPLICATE_MODEL = "cuuupid/idm-vton:c871bb9b046607b680449ecbae55fd8c6d945e0a4948537d9f1e6fecbf7c7bf"


def make_idempotency_key(user_id: str, garment_url: str, person_url: str) -> str:
    """Deterministic key based on user + input images."""
    raw = f"{user_id}|{garment_url}|{person_url}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


class VTONService:
    """
    Virtual Try-On orchestrator.
    Tries HuggingFace Spaces first (free), falls back to Replicate.
    """

    def __init__(self, supabase):
        self.supabase = supabase

    def submit(
        self,
        user_id: str,
        run_id: str,
        garment_image_url: str,
        person_image_url: str,
    ) -> dict:
        """
        Submit a VTON job. Tries HF Spaces → Replicate.
        Returns the updated vton_runs row.
        """
        # Update status to 'processing'
        started_at = datetime.now(timezone.utc)
        self._update_run(run_id, {"status": "processing", "started_at": started_at.isoformat()})

        try:
            result_url, provider, cost = self._run_huggingface(
                garment_image_url, person_image_url
            )
        except Exception as hf_err:
            logger.warning(f"HuggingFace VTON failed ({hf_err}), trying Replicate...")
            try:
                result_url, provider, cost = self._run_replicate(
                    garment_image_url, person_image_url
                )
            except Exception as rep_err:
                logger.error(f"Replicate VTON also failed: {rep_err}")
                self._update_run(run_id, {
                    "status": "failed",
                    "failed_at": _now(),
                    "error_message": f"HF: {hf_err}  |  Replicate: {rep_err}",
                    "latency_ms": int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000),
                })
                raise RuntimeError(f"VTON failed on all providers.") from rep_err

        # Store result in Supabase storage
        stored_url = self._store_result(user_id, run_id, result_url)

        self._update_run(run_id, {
            "status": "completed",
            "completed_at": _now(),
            "result_image_url": stored_url,
            "provider": provider,
            "provider_cost_usd": cost,
            "cost_estimate_usd": cost,
            "latency_ms": int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000),
        })

        return {"run_id": run_id, "status": "completed", "result_image_url": stored_url}

    # ── HuggingFace Spaces ─────────────────────────────────────────────────────

    def _run_huggingface(self, garment_url: str, person_url: str) -> tuple[str, str, float]:
        """
        Run IDM-VTON via HuggingFace Spaces Gradio API (free).
        Returns (result_url, provider, cost_usd).
        """
        from gradio_client import Client, handle_file

        logger.info(f"Submitting to HuggingFace Space: {HF_SPACE}")
        client = Client(HF_SPACE)

        result = client.predict(
            dict(background=handle_file(garment_url), layers=[], composite=None),
            dict(background=handle_file(person_url), layers=[], composite=None),
            "upper_body",   # category
            True,           # is_checked (auto crop)
            True,           # is_checked_crop
            30,             # denoise steps
            42,             # seed
            api_name="/tryon",
        )

        # result is a tuple: (output_image_path, masked_image_path)
        output_path = result[0] if isinstance(result, (list, tuple)) else result
        if not output_path:
            raise RuntimeError("HuggingFace returned empty result.")

        logger.info("HuggingFace VTON completed.")
        return str(output_path), "huggingface", HF_COST_USD

    # ── Replicate ──────────────────────────────────────────────────────────────

    def _run_replicate(self, garment_url: str, person_url: str) -> tuple[str, str, float]:
        """
        Run IDM-VTON via Replicate API (paid fallback ~$0.05/run).
        Returns (result_url, provider, cost_usd).
        Requires REPLICATE_API_TOKEN env var.
        """
        import replicate

        token = os.getenv("REPLICATE_API_TOKEN")
        if not token:
            raise RuntimeError("REPLICATE_API_TOKEN not set.")

        logger.info("Submitting to Replicate IDM-VTON...")
        output = replicate.run(
            REPLICATE_MODEL,
            input={
                "human_img": person_url,
                "garm_img": garment_url,
                "garment_des": "clothing item",
                "category": "upper_body",
                "is_checked": True,
                "is_checked_crop": True,
                "denoise_steps": 30,
                "seed": 42,
            }
        )

        result_url = output[0] if isinstance(output, list) else str(output)
        logger.info(f"Replicate VTON completed: {result_url}")
        return result_url, "replicate", REPLICATE_COST_USD

    # ── Storage ────────────────────────────────────────────────────────────────

    def _store_result(self, user_id: str, run_id: str, image_path_or_url: str) -> str:
        """
        Upload the VTON result image to Supabase `tryon_private` bucket.
        Returns the stored image URL.
        """
        import requests
        from pathlib import Path

        bucket = "tryon_private"
        storage_path = f"{user_id}/{run_id}/result.jpg"

        try:
            # If it's a local file path (HuggingFace returns local paths)
            p = Path(image_path_or_url)
            if p.exists():
                with open(p, "rb") as f:
                    image_bytes = f.read()
            else:
                # Download from URL (Replicate returns URLs)
                resp = requests.get(image_path_or_url, timeout=30)
                resp.raise_for_status()
                image_bytes = resp.content

            self.supabase.storage.from_(bucket).upload(
                storage_path,
                image_bytes,
                {"content-type": "image/jpeg", "upsert": "true"},
            )

            stored_url = self.supabase.storage.from_(bucket).get_public_url(storage_path)
            logger.info(f"VTON result stored: {stored_url}")
            return stored_url

        except Exception as e:
            logger.error(f"Failed to store VTON result: {e}")
            # Return original URL as fallback
            return image_path_or_url

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _update_run(self, run_id: str, fields: dict) -> None:
        try:
            self.supabase.table("vton_runs").update(fields).eq("id", run_id).execute()
        except Exception as e:
            logger.error(f"Failed to update vton_run {run_id}: {e}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
