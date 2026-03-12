"""
Segmentation service:
- MVP default: rembg (U2Net)
- Optional: SAM/SAM2 if installed and enabled
"""

from __future__ import annotations

import io
import logging
import os
from typing import Optional

import numpy as np
from PIL import Image
from rembg import remove

logger = logging.getLogger(__name__)


class SegmentationService:
    def __init__(self):
        self.provider = os.getenv("SEGMENTATION_PROVIDER", "rembg").strip().lower()
        self.sam_variant = os.getenv("SAM_VARIANT", "sam").strip().lower()
        self._sam_predictor = None

    def segment(self, image_bytes: bytes) -> bytes:
        if self.provider in {"sam", "sam2"}:
            out = self._segment_sam(image_bytes)
            if out is not None:
                return out
            logger.warning("SAM segmentation unavailable; falling back to rembg.")
        return self._segment_rembg(image_bytes)

    def _segment_rembg(self, image_bytes: bytes) -> bytes:
        return remove(image_bytes)

    def _segment_sam(self, image_bytes: bytes) -> Optional[bytes]:
        """
        Optional SAM path. Requires local install of segment-anything (+ checkpoint).
        """
        try:
            predictor = self._get_sam_predictor()
            if predictor is None:
                return None

            pil = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            image = np.array(pil)
            predictor.set_image(image)

            # Automatic whole-image foreground proposal.
            h, w = image.shape[:2]
            box = np.array([0, 0, w - 1, h - 1])
            masks, scores, _ = predictor.predict(box=box, multimask_output=True)
            if masks is None or len(masks) == 0:
                return None

            idx = int(np.argmax(scores))
            mask = masks[idx].astype(np.uint8) * 255

            rgba = np.dstack([image, mask])
            out = Image.fromarray(rgba, mode="RGBA")
            buf = io.BytesIO()
            out.save(buf, format="PNG")
            return buf.getvalue()
        except Exception as e:
            logger.warning(f"SAM segmentation failed: {e}")
            return None

    def _get_sam_predictor(self):
        if self._sam_predictor is not None:
            return self._sam_predictor

        ckpt = os.getenv("SAM_CHECKPOINT_PATH")
        if not ckpt:
            return None

        try:
            from segment_anything import sam_model_registry, SamPredictor

            model_type = os.getenv("SAM_MODEL_TYPE", "vit_b")
            device = os.getenv("SAM_DEVICE", "mps")
            sam = sam_model_registry[model_type](checkpoint=ckpt)
            sam.to(device=device)
            self._sam_predictor = SamPredictor(sam)
            return self._sam_predictor
        except Exception as e:
            logger.warning(f"Unable to initialize SAM predictor: {e}")
            return None

