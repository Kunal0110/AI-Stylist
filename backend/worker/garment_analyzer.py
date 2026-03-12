"""
Garment Analyzer Worker

Performs:
1. Background removal using rembg (U-2-Net).
2. Landmark detection (simulated DeepFashion2 logic via heuristic/ONNX).
3. DeepFashion2-style category inference from image.
4. Embedding generation (FashionCLIP).
5. Updates Supabase records.
"""

import logging
import io
import os
import sys
import numpy as np
from PIL import Image
from supabase import Client
from typing import Optional

from worker.embedding_generator import FashionCLIPEmbedder
from worker.deepfashion2_classifier import classify_garment_category
from worker.hrnet_landmark_service import HRNetDeepFashion2LandmarkService
from worker.segmentation_service import SegmentationService
from worker.fit_reliability import compute_landmark_reliability
from worker.wardrobe_visual_profile import extract_wardrobe_visual_profile


logger = logging.getLogger(__name__)

if sys.platform == "darwin":
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    os.environ.setdefault("OMP_NUM_THREADS", os.getenv("AI_STYLIST_OMP_THREADS", "1"))

STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing" 
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


# Global embedder instance (lazy load or reuse)
_embedder: Optional[FashionCLIPEmbedder] = None
_segmenter: Optional[SegmentationService] = None
_landmarker: Optional[HRNetDeepFashion2LandmarkService] = None

def get_embedder():
    global _embedder
    if _embedder is None:
        _embedder = FashionCLIPEmbedder()
    return _embedder


def get_segmenter():
    global _segmenter
    if _segmenter is None:
        _segmenter = SegmentationService()
    return _segmenter


def get_landmarker():
    global _landmarker
    if _landmarker is None:
        _landmarker = HRNetDeepFashion2LandmarkService()
    return _landmarker

def analyze_garment_background_task(
    supabase: Client, 
    item_id: str, 
    image_bytes: bytes, 
    anchor_measurement: Optional[float] = None,
    job_id: Optional[str] = None,
    upload_type_hint: Optional[str] = None,
):
    """
    Background task wrapper for analyze_garment.
    """
    try:
        logger.info(f"🧵 Starting analysis for item {item_id}")
        if job_id:
            try:
                supabase.table("jobs").update({
                    "status": "processing",
                    "progress": 20,
                }).eq("id", job_id).execute()
            except Exception:
                pass
        
        # 1. Background Removal (rembg default; optional SAM provider).
        output_image_bytes = get_segmenter().segment(image_bytes)
        if job_id:
            try:
                supabase.table("jobs").update({"progress": 45}).eq("id", job_id).execute()
            except Exception:
                pass
        
        # Upload mask to storage
        mask_path = f"masks/{item_id}.png"
        supabase.storage.from_("wardrobe_private").upload(
            path=mask_path,
            file=output_image_bytes,
            file_options={"content-type": "image/png", "upsert": "true"}
        )
        
        # Get signed URL for mask
        mask_url_resp = supabase.storage.from_("wardrobe_private").create_signed_url(mask_path, 60 * 60 * 24 * 365)
        mask_url = mask_url_resp.get("signedURL")
        
        if not mask_url:
            raise Exception("Failed to get mask signed URL")
        
        # 2. Landmark Detection (HRNet-W48 DeepFashion2 when configured).
        if not output_image_bytes:
            raise Exception("rembg returned empty bytes")

        try:
            pil_image = Image.open(io.BytesIO(output_image_bytes))
        except Exception as e:
            logger.error(f"Failed to open PIL image from bytes: {e}")
            raise

        landmarks = get_landmarker().detect(pil_image)
        if job_id:
            try:
                supabase.table("jobs").update({"progress": 70}).eq("id", job_id).execute()
            except Exception:
                pass
        
        # 2b. Pixel-to-CM Scaling
        if anchor_measurement and landmarks.get("bbox"):
            # Assume anchor is the width of the item (e.g. user measured chest/waist width or item width)
            # Or assume anchor is a known reference object in the scene.
            # Simplified: User provides "Item Width in CM" (e.g. from a ruler).
            # We map bbox width to this.
            bbox = landmarks["bbox"]
            pixel_width = bbox[2] - bbox[0]
            
            if pixel_width > 0:
                scale_factor = anchor_measurement / pixel_width
                landmarks["real_world"] = {
                    "scale_factor": scale_factor,
                    "unit": "cm",
                    "width_cm": anchor_measurement,
                    "height_cm": (bbox[3] - bbox[1]) * scale_factor
                }
        
        # Convert RGBA to RGB for model inference.
        rgb_image = Image.new("RGB", pil_image.size, (255, 255, 255))
        if pil_image.mode == 'RGBA':
            rgb_image.paste(pil_image, mask=pil_image.split()[3])  # alpha channel
        else:
            rgb_image = pil_image.convert("RGB")

        # 3. DeepFashion2-style category classification + FashionCLIP embedding.
        inferred_category = "apparel"
        category_prediction = {
            "category": "apparel",
            "confidence": 0.0,
            "source": "classification_fallback",
            "label": "unknown",
            "candidates": [],
        }
        embedding_list = None
        try:
            embedder = get_embedder()
            category_prediction = classify_garment_category(
                rgb_image,
                embedder=embedder,
                landmarks=landmarks if isinstance(landmarks, dict) else None,
                user_hint_category=upload_type_hint,
            )
            inferred_category = category_prediction.get("category") or "apparel"

            embedding = embedder.generate_embedding(rgb_image)
            # embedding is numpy array of shape (512,)
            embedding_list = embedding.tolist()
            logger.info("Generated FashionCLIP embedding")
            
        except Exception as e:
            logger.error(f"Classification/embedding generation failed: {e}")
            # Continue without embedding/category override
            inferred_category = "apparel"

        visual_profile = {}
        try:
            visual_profile = extract_wardrobe_visual_profile(
                rgb_image,
                category=inferred_category,
                landmarks=landmarks if isinstance(landmarks, dict) else None,
            )
            
            # Phase 8: Aggressively override DeepFashion2 category with Gemini Vision category if present
            vision_cat = visual_profile.get("vision_analysis", {}).get("category")
            if vision_cat and isinstance(vision_cat, str) and vision_cat.strip():
                # Clean up the output to make sure it matches DB enums
                clean_cat = vision_cat.strip().lower().replace(" ", "")
                if clean_cat in {"tshirts", "shirts", "pants", "jeans", "dresses", "skirts", "shorts", "sweaters", "jackets", "coats", "suits", "activewear", "swimwear", "intimates", "shoes", "accessories"}:
                    inferred_category = clean_cat
                    category_prediction["category"] = clean_cat
                    category_prediction["source"] = "vision_llm_override"
                    category_prediction["label"] = clean_cat
                    logger.info(f"✨ Gemini Vision overrode category to: {clean_cat}")
                    
        except Exception as e:
            logger.warning(f"visual profile extraction failed: {e}")
            visual_profile = {}

        if isinstance(landmarks, dict):
            landmarks["category_prediction"] = category_prediction
            if visual_profile:
                landmarks["visual_profile"] = visual_profile
            expected_points = 6 if inferred_category in {"pants", "jeans"} else 4
            landmarks["measurement_reliability"] = compute_landmark_reliability(
                landmarks.get("keypoints"),
                expected_points=expected_points,
                avg_confidence=float(landmarks.get("avg_confidence") or 0.0),
                anchor_measurement=anchor_measurement,
                bbox=landmarks.get("bbox"),
            )

        # 4. Update DB
        update_data = {
            "mask_url": mask_url,
            "landmarks": landmarks,
            "category": inferred_category,
            "color": (visual_profile.get("primary_color") if isinstance(visual_profile, dict) else None),
            "fit_type": (visual_profile.get("fit_vibe") if isinstance(visual_profile, dict) else None),
            "status": "analyzed",
            "error_code": None,
            "error_message": None,
        }
        if embedding_list:
            update_data["embedding"] = embedding_list
            
        supabase.table("user_wardrobe").update(update_data).eq("id", item_id).execute()
        if upload_type_hint:
            try:
                supabase.table("user_wardrobe").update({
                    "upload_type_hint": str(upload_type_hint).strip().lower(),
                }).eq("id", item_id).execute()
            except Exception:
                pass
        
        if job_id:
            try:
                supabase.table("jobs").update({
                    "status": "completed",
                    "progress": 100,
                    "result": {"item_id": item_id, "status": "analyzed"},
                }).eq("id", job_id).execute()
            except Exception:
                pass

        
    except Exception as e:
        logger.error(f"❌ Analysis failed for {item_id}: {e}")
        try:
            supabase.table("user_wardrobe").update({
                "status": "failed",
                "error_code": "GARMENT_ANALYSIS_FAILED",
                "error_message": str(e)
            }).eq("id", item_id).execute()
        except:
            pass # ensure we don't crash the worker completely if DB fails
        if job_id:
            try:
                supabase.table("jobs").update({
                    "status": "failed",
                    "progress": 100,
                    "error_code": "GARMENT_ANALYSIS_FAILED",
                    "error_message": str(e)[:500],
                }).eq("id", job_id).execute()
            except Exception:
                pass
        raise


def detect_landmarks_heuristic(pil_image: Image.Image) -> dict:
    """
    Detects landmarks using the alpha mask of the removed background.
    Finds bounding box and estimates shoulder/waist/hem points.
    mimicking DeepFashion2 structure.
    """
    # Convert to numpy
    img_array = np.array(pil_image)
    if img_array.shape[2] < 4:
        return {} # No alpha

    alpha = img_array[:, :, 3]
    
    # Find bounding box of the garment
    rows = np.any(alpha > 10, axis=1)
    cols = np.any(alpha > 10, axis=0)
    
    if not np.any(rows) or not np.any(cols):
        return {} # Empty image
        
    ymin, ymax = np.where(rows)[0][[0, -1]]
    xmin, xmax = np.where(cols)[0][[0, -1]]
    
    width = xmax - xmin
    height = ymax - ymin
    
    # Simple heuristics for "upper body" landmarks (DeepFashion2 subset)
    # 5: left shoulder, 6: right shoulder
    # 7: left elbow, 8: right elbow (hard to guess)
    # 9: left wrist, 10: right wrist
    # 1: top neck, 2: bottom neck (approximate)
    
    # Left Shoulder: ~15% from top, ~20% from left of bbox
    left_shoulder = [int(xmin + width * 0.2), int(ymin + height * 0.15), 1] # x, y, visible
    right_shoulder = [int(xmin + width * 0.8), int(ymin + height * 0.15), 1]
    
    # Waist/Hem: bottom corners of bbox (approx)
    left_hem = [int(xmin + width * 0.2), int(ymax - height * 0.05), 1]
    right_hem = [int(xmin + width * 0.8), int(ymax - height * 0.05), 1]
    
    center = [int(xmin + width/2), int(ymin + height/2), 1]

    return {
        "source": "heuristic_v1",
        "bbox": [int(xmin), int(ymin), int(xmax), int(ymax)],
        "keypoints": {
            "left_shoulder": left_shoulder,
            "right_shoulder": right_shoulder,
            "left_hem": left_hem,
            "right_hem": right_hem,
            "center": center
        }
    }
