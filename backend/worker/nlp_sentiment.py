import logging
import os
from typing import Dict, List, Any

# Disable tokenizers parallelism warning
os.environ["TOKENIZERS_PARALLELISM"] = "false"

_classifier = None

def _get_classifier():
    """Lazy load the lightweight typeform/distilbert-base-uncased-mnli zero-shot classifier."""
    global _classifier
    if _classifier is None:
        try:
            from transformers import pipeline
            import torch
            logging.getLogger(__name__).info("Downloading/Loading typeform/distilbert-base-uncased-mnli for review sentiment...")
            
            # Use MPS (Apple Silicon), CUDA, or CPU
            device = "cpu"
                
            _classifier = pipeline(
                "zero-shot-classification",
                model="typeform/distilbert-base-uncased-mnli",
                device=device
            )
            logging.getLogger(__name__).info(f"Loaded NLP model successfully on {device}.")
        except ImportError:
            logging.getLogger(__name__).error("transformers or torch not installed. Cannot load NLP model.")
            raise
    return _classifier

def analyze_review_sentiments(reviews: List[str]) -> Dict[str, float]:
    """
    Given a list of review texts, runs zero-shot classification to extract 
    confidence in three axes: fit, quality, and comfort.
    Returns the average positive sentiment (0.0 to 1.0) for each axis.
    """
    if not reviews:
        return {"fit_sentiment": 0.5, "quality_sentiment": 0.5, "comfort_sentiment": 0.5}

    classifier = _get_classifier()
    
    # We want to know if the review indicates GOOD fit, GOOD quality, GOOD comfort
    labels = ["perfect fit", "poor fit", "high quality", "low quality", "comfortable", "uncomfortable"]
    
    total_fit_score = 0.0
    total_qual_score = 0.0
    total_comf_score = 0.0
    valid_reviews = 0
    
    for text in reviews[:10]: # Limit to 10 to keep inference bounded
        if not text or len(text.strip()) < 10:
            continue
            
        try:
            # Multi-label because a review can be both comfortable and high quality
            res = classifier(text, candidate_labels=labels, multi_label=True)
            scores = dict(zip(res["labels"], res["scores"]))
            
            # Normalize axes from the independent uncalibrated probabilities
            # E.g., fit_score = Good Fit vs Bad Fit relative weight
            fit_good = scores.get("perfect fit", 0)
            fit_bad = scores.get("poor fit", 0)
            fit_score = fit_good / (fit_good + fit_bad + 1e-9) if (fit_good + fit_bad) > 0.1 else 0.5
            
            qual_good = scores.get("high quality", 0)
            qual_bad = scores.get("low quality", 0)
            qual_score = qual_good / (qual_good + qual_bad + 1e-9) if (qual_good + qual_bad) > 0.1 else 0.5
            
            comf_good = scores.get("comfortable", 0)
            comf_bad = scores.get("uncomfortable", 0)
            comf_score = comf_good / (comf_good + comf_bad + 1e-9) if (comf_good + comf_bad) > 0.1 else 0.5
            
            total_fit_score += fit_score
            total_qual_score += qual_score
            total_comf_score += comf_score
            valid_reviews += 1
            
        except Exception as e:
            logging.getLogger(__name__).error(f"Text analysis failed for review: {e}")
            
    if valid_reviews == 0:
        return {"fit_sentiment": 0.5, "quality_sentiment": 0.5, "comfort_sentiment": 0.5}
        
    return {
        "fit_sentiment": total_fit_score / valid_reviews,
        "quality_sentiment": total_qual_score / valid_reviews,
        "comfort_sentiment": total_comf_score / valid_reviews
    }
