"""
Backfill catalog garment landmarks (pants-focused) using HRNet DeepFashion2 service.

Usage:
  cd backend
  source venv/bin/activate
  python backfill_catalog_landmarks.py --limit 300
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from typing import Any

import requests
from PIL import Image
from dotenv import load_dotenv
from supabase import create_client

from worker.hrnet_landmark_service import HRNetDeepFashion2LandmarkService
from worker.fit_reliability import compute_landmark_reliability


def _client():
    load_dotenv()
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY are required")
    return create_client(url, key)


def _download(url: str) -> Image.Image | None:
    try:
        r = requests.get(url, timeout=12, headers={"User-Agent": "AIStylist-LandmarkBackfill/1.0"})
        r.raise_for_status()
        return Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:
        return None


def _upsert_confidence_fact(supabase, product_id: str, reliability: float) -> None:
    payload = {
        "product_id": product_id,
        "measurement_reliability": reliability,
    }
    try:
        supabase.table("confidence_facts").upsert(payload, on_conflict="product_id").execute()
    except Exception:
        try:
            existing = (
                supabase.table("confidence_facts")
                .select("product_id")
                .eq("product_id", product_id)
                .limit(1)
                .execute()
                .data
            )
            if existing:
                supabase.table("confidence_facts").update(
                    {"measurement_reliability": reliability}
                ).eq("product_id", product_id).execute()
            else:
                supabase.table("confidence_facts").insert(
                    {"product_id": product_id, "measurement_reliability": reliability}
                ).execute()
        except Exception:
            pass


def run(limit: int, category: str | None = None, offset: int = 0):
    supabase = _client()
    detector = HRNetDeepFashion2LandmarkService()

    scan_limit = max(100, int(limit))
    try:
        rows = (
            supabase.table("products")
            .select("id,name,brand,category,primary_image_url")
            .order("brand")
            .range(offset, offset + (scan_limit * 3) - 1)
            .execute()
            .data
            or []
        )
    except Exception:
        rows = (
            supabase.table("products")
            .select("id,name,brand,category,primary_image_url")
            .range(offset, offset + (scan_limit * 4) - 1)
            .execute()
            .data
            or []
        )

    wanted = {category.lower()} if category else {"pants", "jeans"}
    rows = [
        r for r in rows
        if r.get("primary_image_url") and ((r.get("category") or "").strip().lower() in wanted)
    ]
    if not rows:
        print("No products found for landmark backfill.")
        return

    ok = 0
    skip = 0
    for row in rows[:limit]:
        pid = row.get("id")
        image_url = row.get("primary_image_url")
        if not pid or not image_url:
            skip += 1
            continue

        img = _download(image_url)
        if img is None:
            skip += 1
            continue

        pred = detector.detect(img, category_hint=(row.get("category") or "pants"))
        reliability = compute_landmark_reliability(
            pred.get("keypoints"),
            expected_points=6,
            avg_confidence=float(pred.get("avg_confidence") or 0.0),
            anchor_measurement=None,
            bbox=pred.get("bbox"),
        )

        payload = {
            "product_id": pid,
            "category": row.get("category"),
            "model_name": "hrnet_w48_deepfashion2",
            "model_version": os.getenv("DEEPFASHION2_HRNET_MODEL_VERSION", "v1"),
            "image_url": image_url,
            "landmarks": pred,
            "avg_confidence": float(pred.get("avg_confidence") or 0.0),
            "reliability_score": reliability,
            "source": "catalog_image",
        }
        try:
            supabase.table("product_landmarks").upsert(payload, on_conflict="product_id,model_name").execute()
            _upsert_confidence_fact(supabase, pid, reliability)
            ok += 1
        except Exception:
            skip += 1

    print(f"Catalog landmark backfill done: updated={ok} skipped={skip} scanned={len(rows[:limit])}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill catalog landmarks with HRNet DeepFashion2 service")
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--category", type=str, default=None, help="Optional single category filter (e.g. pants)")
    args = parser.parse_args()
    try:
        run(limit=args.limit, category=args.category, offset=args.offset)
    except Exception as e:
        print(f"Failed: {e}")
        sys.exit(1)
