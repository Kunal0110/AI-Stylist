"""
DeepFashion2-style garment category classifier for wardrobe uploads.

Implementation notes:
- Uses FashionCLIP zero-shot scoring against a DeepFashion2-inspired garment label set.
- Keeps output deterministic and fast for request-time worker usage.
- Returns canonical taxonomy categories used across the API.
"""

from __future__ import annotations

import logging
from typing import Optional, Any

import numpy as np
import torch
from PIL import Image

from worker.category_taxonomy import canonicalize_category
from worker.embedding_generator import FashionCLIPEmbedder

logger = logging.getLogger(__name__)

# DeepFashion2-inspired labels mapped into app taxonomy.
_LABEL_TO_CANONICAL: list[tuple[str, str]] = [
    ("t-shirt", "tshirts"),
    ("shirt", "shirts"),
    ("polo shirt", "polos"),
    ("sweater", "sweaters"),
    ("hoodie", "hoodies"),
    ("jacket", "jackets"),
    ("coat", "coats"),
    ("blazer", "blazers"),
    ("vest", "vests"),
    ("suit", "suits"),
    ("jeans", "jeans"),
    ("trousers", "pants"),
    ("shorts", "shorts"),
    ("skirt", "skirts"),
    ("leggings", "leggings"),
    ("dress", "dresses"),
    ("jumpsuit", "jumpsuits"),
    ("shoe", "shoes"),
    ("bag", "bags"),
    ("hat", "hats"),
    ("socks", "socks"),
    ("belt", "belts"),
    ("underwear", "underwear"),
    ("sportswear", "activewear"),
    ("swimwear", "swimwear"),
    ("loungewear", "loungewear"),
]

_PROMPTS = [f"a product photo of a {label}" for label, _ in _LABEL_TO_CANONICAL]
_TEXT_EMBEDDINGS: Optional[torch.Tensor] = None


def _prepare_text_embeddings(embedder: FashionCLIPEmbedder) -> torch.Tensor:
    global _TEXT_EMBEDDINGS
    if _TEXT_EMBEDDINGS is not None:
        return _TEXT_EMBEDDINGS

    inputs = embedder.processor(text=_PROMPTS, return_tensors="pt", padding=True, truncation=True)
    inputs = {k: v.to(embedder.device) for k, v in inputs.items()}
    with torch.no_grad():
        text_features = embedder.model.get_text_features(**inputs)
        text_features = text_features / text_features.norm(p=2, dim=-1, keepdim=True)
    _TEXT_EMBEDDINGS = text_features
    return _TEXT_EMBEDDINGS


def _rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode == "RGBA":
        out = Image.new("RGB", image.size, (255, 255, 255))
        out.paste(image, mask=image.split()[3])
        return out
    return image.convert("RGB")


def _normalize_confidences(scores: np.ndarray) -> np.ndarray:
    # Stable softmax.
    shifted = scores - np.max(scores)
    exps = np.exp(shifted)
    total = np.sum(exps)
    if total <= 0:
        return np.zeros_like(scores)
    return exps / total


def classify_garment_category(
    image: Image.Image,
    *,
    embedder: FashionCLIPEmbedder,
    landmarks: Optional[dict[str, Any]] = None,
    user_hint_category: Optional[str] = None,
    top_k: int = 4,
) -> dict[str, Any]:
    """
    Classify garment category from uploaded image.
    Returns canonical category + confidence + debug candidates.
    """
    try:
        rgb = _rgb(image)
        image_inputs = embedder.processor(images=rgb, return_tensors="pt")
        image_inputs = {k: v.to(embedder.device) for k, v in image_inputs.items()}

        with torch.no_grad():
            image_features = embedder.model.get_image_features(**image_inputs)
            image_features = image_features / image_features.norm(p=2, dim=-1, keepdim=True)

        text_features = _prepare_text_embeddings(embedder)
        # cosine since both normalized.
        sims = torch.matmul(image_features, text_features.T).detach().cpu().numpy().flatten()
        probs = _normalize_confidences(sims)

        order = np.argsort(-probs)
        best_idx = int(order[0])
        best_label, best_canonical = _LABEL_TO_CANONICAL[best_idx]
        best_prob = float(probs[best_idx])

        candidates: list[dict[str, Any]] = []
        for idx in order[: max(1, min(top_k, len(order)))]:
            label, canonical = _LABEL_TO_CANONICAL[int(idx)]
            candidates.append(
                {
                    "label": label,
                    "category": canonical,
                    "confidence": round(float(probs[int(idx)]), 4),
                }
            )

        # Light geometry prior using bbox aspect ratio.
        if landmarks and isinstance(landmarks, dict):
            bbox = landmarks.get("bbox")
            if isinstance(bbox, list) and len(bbox) == 4:
                w = max(1.0, float(bbox[2] - bbox[0]))
                h = max(1.0, float(bbox[3] - bbox[1]))
                ratio = h / w
                # Tall silhouettes are more likely dresses/jumpsuits.
                if ratio > 1.55 and best_canonical in {"shirts", "tshirts", "polos", "sweaters"}:
                    for cand in candidates:
                        if cand["category"] in {"dresses", "jumpsuits"} and cand["confidence"] > max(0.18, best_prob * 0.78):
                            best_canonical = cand["category"]
                            best_label = cand["label"]
                            best_prob = float(cand["confidence"])
                            break

        hint_normalized = canonicalize_category((user_hint_category or "").strip().lower()) if user_hint_category else None
        hint_applied = False
        if hint_normalized:
            hint_candidate = next((c for c in candidates if c.get("category") == hint_normalized), None)
            # Treat user hint as a prior: apply only when the model is low-confidence or the hint is close.
            if hint_candidate:
                hint_conf = float(hint_candidate.get("confidence") or 0.0)
                if hint_conf >= max(0.08, best_prob * 0.78) or best_prob < 0.35:
                    best_canonical = hint_normalized
                    best_label = str(hint_candidate.get("label") or best_label)
                    best_prob = max(best_prob, hint_conf)
                    hint_applied = True
            elif best_prob < 0.22:
                best_canonical = hint_normalized
                hint_applied = True

        normalized = canonicalize_category(best_canonical) or best_canonical or "apparel"
        if not normalized:
            normalized = "apparel"

        return {
            "category": normalized,
            "confidence": round(best_prob, 4),
            "source": "deepfashion2_zero_shot+user_hint" if hint_applied else "deepfashion2_zero_shot",
            "label": best_label,
            "candidates": candidates,
            "user_hint_category": hint_normalized,
            "user_hint_applied": hint_applied,
        }
    except Exception as e:
        logger.warning(f"DeepFashion2-style classification failed: {e}")
        return {
            "category": "apparel",
            "confidence": 0.0,
            "source": "classification_fallback",
            "label": "unknown",
            "candidates": [],
        }
