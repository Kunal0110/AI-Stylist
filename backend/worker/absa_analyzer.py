"""
Sprint 7: ABSA Analyzer using DeBERTa-v3 Zero-Shot NLI

Performs Aspect-Based Sentiment Analysis on review text.
Uses zero-shot classification (no fine-tuning needed) via Natural Language Inference.

Aspects: fabric, softness, stretch, durability, fit, sizing
"""

import logging
from typing import Optional
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

MODEL_VERSION = "deberta-v3-small-nli-v1"

# ─── Aspect Definitions ───────────────────────────────────────────────────────
# Each aspect has positive/negative hypothesis templates for NLI classification

ASPECT_HYPOTHESES = {
    "softness": {
        "positive": "This clothing feels soft, smooth, and comfortable against the skin.",
        "negative": "This clothing feels rough, scratchy, itchy, or uncomfortable against the skin.",
    },
    "fabric": {
        "positive": "The fabric quality is excellent, premium, and well-made.",
        "negative": "The fabric quality is poor, cheap, thin, or disappointing.",
    },
    "stretch": {
        "positive": "The fabric is stretchy, flexible, and moves well with the body.",
        "negative": "The fabric is stiff, rigid, and has no stretch or flexibility.",
    },
    "durability": {
        "positive": "This clothing is durable, holds up well, and lasts a long time.",
        "negative": "This clothing falls apart quickly, shrinks, fades, or wears out fast.",
    },
    "fit": {
        "positive": "The fit is great, flattering, and true to expectations.",
        "negative": "The fit is bad, unflattering, or very different from expectations.",
    },
    "sizing": {
        "positive": "The sizing is accurate and true to size.",
        "negative": "The sizing runs small, large, or is inconsistent.",
    },
}

ASPECTS = list(ASPECT_HYPOTHESES.keys())
N_THRESHOLD_RELIABLE = 20  # Below this, the bar renders as striped in the UI


@dataclass
class ABSAResult:
    """Result of ABSA analysis for a single review."""
    softness: Optional[str] = None     # "positive" | "negative" | "neutral"
    fabric: Optional[str] = None
    stretch: Optional[str] = None
    durability: Optional[str] = None
    fit: Optional[str] = None
    sizing: Optional[str] = None
    model_version: str = MODEL_VERSION

    def to_dict(self) -> dict:
        return {
            "softness": self.softness,
            "fabric": self.fabric,
            "stretch": self.stretch,
            "durability": self.durability,
            "fit": self.fit,
            "sizing": self.sizing,
            "model_version": self.model_version,
        }


class ABSAAnalyzer:
    """
    DeBERTa-v3 based Aspect-Based Sentiment Analyzer.
    Uses zero-shot NLI for classification — no fine-tuning needed.
    """

    def __init__(self):
        self._pipeline = None

    def _load_pipeline(self):
        """Lazy-load the model to avoid startup overhead."""
        if self._pipeline is None:
            try:
                from transformers import pipeline
                logger.info("Loading DeBERTa-v3 NLI pipeline...")
                self._pipeline = pipeline(
                    "zero-shot-classification",
                    model="cross-encoder/nli-deberta-v3-small",
                    device=-1,  # CPU; set to 0 for GPU
                )
                logger.info("DeBERTa-v3 loaded successfully.")
            except Exception as e:
                logger.error(f"Failed to load DeBERTa-v3: {e}")
                raise

    def analyze_review(self, review_text: str) -> ABSAResult:
        """
        Analyze a single review text for all aspects.
        Uses zero-shot classification with candidate_labels for each aspect.
        Returns ABSAResult with sentiment for each aspect.
        """
        self._load_pipeline()

        result = ABSAResult()
        text = review_text[:512]  # Truncate to model max length

        for aspect, hypotheses in ASPECT_HYPOTHESES.items():
            try:
                # Use zero-shot classification: classify text against labeled hypotheses
                output = self._pipeline(
                    text,
                    candidate_labels=[
                        hypotheses["positive"],
                        hypotheses["negative"],
                    ],
                    multi_label=False,
                )

                # Get winning label index and its score
                best_label = output["labels"][0]
                best_score = output["scores"][0]

                # Only assign if confident enough (threshold: 0.45)
                if best_score < 0.45:
                    sentiment = "neutral"
                elif best_label == hypotheses["positive"]:
                    sentiment = "positive"
                else:
                    sentiment = "negative"

                setattr(result, aspect, sentiment)
            except Exception as e:
                logger.warning(f"ABSA failed for aspect {aspect}: {e}")
                setattr(result, aspect, None)

        return result

    def analyze_batch(self, reviews: list[str]) -> list[ABSAResult]:
        """Analyze a list of review texts."""
        results = []
        for i, text in enumerate(reviews):
            logger.debug(f"Analyzing review {i+1}/{len(reviews)}")
            results.append(self.analyze_review(text))
        return results


# ─── Singleton ────────────────────────────────────────────────────────────────
_analyzer_instance: Optional[ABSAAnalyzer] = None


def get_analyzer() -> ABSAAnalyzer:
    global _analyzer_instance
    if _analyzer_instance is None:
        _analyzer_instance = ABSAAnalyzer()
    return _analyzer_instance
