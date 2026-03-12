from celery import Celery
from dotenv import load_dotenv
import os
import base64
import logging
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from supabase import create_client

# Load environment variables
load_dotenv()
logger = logging.getLogger(__name__)

# macOS ML stack safety (PyTorch / OpenCV / MMPose / ONNX / FAISS can each pull
# libomp). Duplicate OpenMP runtime init aborts the Celery worker on image upload.
# This is an unsafe workaround but pragmatic for local Apple Silicon development.
if sys.platform == "darwin":
    if os.getenv("KMP_DUPLICATE_LIB_OK") is None:
        os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
    os.environ.setdefault("OMP_NUM_THREADS", os.getenv("AI_STYLIST_OMP_THREADS", "1"))
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")

# Redis URL from Upstash / managed Redis
def _normalize_redis_url(url: str) -> str:
    """
    Celery requires `ssl_cert_reqs` for rediss:// URLs.
    Normalize URL so local/dev runs don't crash on secure Redis URLs that omit it.
    """
    if not url or not url.startswith("rediss://"):
        return url
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if "ssl_cert_reqs" not in query:
        query["ssl_cert_reqs"] = os.getenv("REDIS_SSL_CERT_REQS", "CERT_NONE")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


REDIS_URL = _normalize_redis_url(os.getenv("REDIS_URL", ""))

if not REDIS_URL:
    raise ValueError("REDIS_URL must be set in .env")


def _default_celery_pool() -> str:
    """
    macOS + PyTorch/MPS/OpenCV/rembg/MMPose often crashes under Celery's default
    prefork pool (native libs + fork => SIGABRT/WorkerLostError).
    Use a safe default on local macOS unless the user explicitly overrides it.
    """
    if os.getenv("CELERY_WORKER_POOL"):
        return os.getenv("CELERY_WORKER_POOL", "prefork")
    if sys.platform == "darwin":
        return "solo"
    return "prefork"


def _default_celery_concurrency(pool: str) -> int:
    if os.getenv("CELERY_WORKER_CONCURRENCY"):
        try:
            return max(1, int(os.getenv("CELERY_WORKER_CONCURRENCY", "1")))
        except Exception:
            return 1
    return 1 if pool == "solo" else 2


CELERY_WORKER_POOL = _default_celery_pool()
CELERY_WORKER_CONCURRENCY = _default_celery_concurrency(CELERY_WORKER_POOL)

# Create Celery app
app = Celery(
    'ai-stylist-worker',
    broker=REDIS_URL,
    backend=REDIS_URL
)

# Celery configuration
app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    task_time_limit=30 * 60,  # 30 minutes
    task_soft_time_limit=25 * 60,  # 25 minutes
    worker_pool=CELERY_WORKER_POOL,
    worker_concurrency=CELERY_WORKER_CONCURRENCY,
    worker_prefetch_multiplier=1,
    task_acks_late=False,
)

logger.warning(
    "Celery worker defaults: pool=%s concurrency=%s (override with CELERY_WORKER_POOL/CELERY_WORKER_CONCURRENCY)",
    CELERY_WORKER_POOL,
    CELERY_WORKER_CONCURRENCY,
)

# ==============================================================================
# TEST TASK
# ==============================================================================

@app.task(bind=True, max_retries=3)
def test_task(self, name: str):
    """Test task to verify worker is running"""
    print(f"👋 Hello from Celery worker! Message: {name}")
    return {
        "message": f"Hello, {name}!",
        "task_id": self.request.id
    }


def _get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
    return create_client(url, key)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _set_job_status(
    supabase,
    job_id: str | None,
    *,
    status: str,
    progress: int | None = None,
    task_id: str | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    result: dict | None = None,
) -> None:
    if not job_id:
        return
    payload: dict = {
        "status": status,
        "updated_at": _now_iso(),
    }
    if progress is not None:
        payload["progress"] = max(0, min(100, int(progress)))
    if task_id:
        payload["task_id"] = task_id
    if error_code is not None:
        payload["error_code"] = error_code
    if error_message is not None:
        payload["error_message"] = error_message
    if result is not None:
        payload["result"] = result
    if status == "processing":
        payload["started_at"] = _now_iso()
    if status in {"completed", "failed"}:
        payload["completed_at"] = _now_iso()
    try:
        supabase.table("jobs").update(payload).eq("id", job_id).execute()
    except Exception as e:
        # Backward-compatible fallback for pre-migration schemas.
        try:
            fallback = dict(payload)
            fallback.pop("updated_at", None)
            fallback.pop("error_code", None)
            fallback.pop("error_message", None)
            supabase.table("jobs").update(fallback).eq("id", job_id).execute()
        except Exception:
            logger.warning(f"Failed to update job {job_id} status={status}: {e}")


@app.task(bind=True, max_retries=3)
def analyze_garment_task(
    self,
    item_id: str,
    image_b64: str,
    anchor_measurement: float | None = None,
    job_id: str | None = None,
    upload_type_hint: str | None = None,
):
    """
    Durable async garment analysis task.
    """
    from worker.garment_analyzer import analyze_garment_background_task

    supabase = _get_supabase()
    _set_job_status(
        supabase,
        job_id,
        status="processing",
        progress=10,
        task_id=self.request.id,
    )
    try:
        image_bytes = base64.b64decode(image_b64.encode("utf-8"))
        analyze_garment_background_task(
            supabase,
            item_id,
            image_bytes,
            anchor_measurement,
            job_id=job_id,
            upload_type_hint=upload_type_hint,
        )
        _set_job_status(
            supabase,
            job_id,
            status="completed",
            progress=100,
            result={"item_id": item_id, "status": "completed"},
            task_id=self.request.id,
        )
        return {"item_id": item_id, "status": "completed"}
    except Exception as e:
        _set_job_status(
            supabase,
            job_id,
            status="failed",
            progress=100,
            error_code="GARMENT_ANALYSIS_FAILED",
            error_message=str(e)[:500],
            task_id=self.request.id,
        )
        raise


@app.task(bind=True, max_retries=2)
def run_vton_task(self, user_id: str, run_id: str, garment_url: str, person_url: str):
    """
    Durable async VTON task.
    """
    from worker.vton_service import VTONService
    from worker.credit_manager import CreditManager

    supabase = _get_supabase()
    cm = CreditManager(supabase)
    vton = VTONService(supabase)
    try:
        result = vton.submit(user_id, run_id, garment_url, person_url)
        return result
    except Exception:
        cm.refund(user_id)
        raise


@app.task(bind=True, max_retries=2)
def analyze_catalog_landmarks_task(
    self,
    product_id: str,
    image_url: str,
    category: str | None = None,
):
    """
    Detect landmarks for a catalog product image (pants-focused fit geometry).
    """
    import requests
    from io import BytesIO
    from PIL import Image
    from worker.hrnet_landmark_service import HRNetDeepFashion2LandmarkService
    from worker.fit_reliability import compute_landmark_reliability

    supabase = _get_supabase()
    detector = HRNetDeepFashion2LandmarkService()
    r = requests.get(image_url, timeout=12, headers={"User-Agent": "AIStylist-CatalogLandmarks/1.0"})
    r.raise_for_status()
    img = Image.open(BytesIO(r.content)).convert("RGB")
    pred = detector.detect(img, category_hint=category)
    reliability = compute_landmark_reliability(
        pred.get("keypoints"),
        expected_points=6 if (category or "").lower() in {"pants", "jeans"} else 4,
        avg_confidence=float(pred.get("avg_confidence") or 0.0),
        bbox=pred.get("bbox"),
    )

    payload = {
        "product_id": product_id,
        "category": category,
        "model_name": "hrnet_w48_deepfashion2",
        "model_version": os.getenv("DEEPFASHION2_HRNET_MODEL_VERSION", "v1"),
        "image_url": image_url,
        "landmarks": pred,
        "avg_confidence": float(pred.get("avg_confidence") or 0.0),
        "reliability_score": reliability,
        "source": "catalog_image",
    }
    supabase.table("product_landmarks").upsert(payload, on_conflict="product_id,model_name").execute()
    try:
        supabase.table("confidence_facts").upsert(
            {"product_id": product_id, "measurement_reliability": reliability},
            on_conflict="product_id",
        ).execute()
    except Exception:
        pass
    return {"product_id": product_id, "reliability_score": reliability}


@app.task(bind=True, max_retries=2)
def extract_style_attributes_task(
    self,
    product_id: str,
    name: str,
    description: str | None = None,
    category: str | None = None,
    brand: str | None = None,
):
    """
    Extract style/fabric/occasion tags from product text.
    """
    from worker.style_attribute_extractor import StyleAttributeExtractor

    supabase = _get_supabase()
    extractor = StyleAttributeExtractor()
    attrs = extractor.extract(
        name=name,
        description=description,
        category=category,
        brand=brand,
    )
    payload = {
        "product_id": product_id,
        "style_tags": attrs.get("style_tags") or [],
        "fabric_tags": attrs.get("fabric_tags") or [],
        "occasion_tags": attrs.get("occasion_tags") or [],
        "color_theory_tags": attrs.get("color_theory_tags") or [],
        "confidence": float(attrs.get("confidence") or 0.5),
        "source": attrs.get("source") or "keyword_rules",
        "model_name": os.getenv("STYLE_ATTR_LLM_MODEL", "gpt-4o-mini"),
        "model_version": os.getenv("STYLE_ATTR_MODEL_VERSION", "v1"),
        "metadata": {"category": category, "brand": brand},
    }
    supabase.table("product_style_attributes").upsert(payload, on_conflict="product_id").execute()
    return {"product_id": product_id, "style_tags": payload["style_tags"]}

# ==============================================================================
# NLP REVIEW SENTIMENT ANALYSIS (Phase 20)
# ==============================================================================

@app.task(bind=True, max_retries=2)
def analyze_review_sentiment_task(
    self,
    product_id: str,
    review_texts: list[str] | None = None,
):
    """
    Run DistilBERT zero-shot NLP sentiment analysis on product reviews.
    If review_texts not provided, fetches from product_reviews table.
    Stores fit_sentiment, quality_sentiment, comfort_sentiment into confidence_facts.
    """
    from worker.nlp_sentiment import analyze_review_sentiments
    from datetime import datetime, timezone

    supabase = _get_supabase()

    if not review_texts:
        try:
            resp = (
                supabase.table("product_reviews")
                .select("review_text")
                .eq("product_source_id", product_id)
                .limit(10)
                .execute()
            )
            review_texts = [r["review_text"] for r in (resp.data or []) if r.get("review_text")]
        except Exception as e:
            logger.error(f"Failed to fetch reviews for {product_id}: {e}")
            return {"product_id": product_id, "status": "no_reviews"}

    if not review_texts:
        return {"product_id": product_id, "status": "no_reviews"}

    scores = analyze_review_sentiments(review_texts)

    payload = {
        "product_id": product_id,
        "fit_sentiment": round(scores["fit_sentiment"], 4),
        "quality_sentiment": round(scores["quality_sentiment"], 4),
        "comfort_sentiment": round(scores["comfort_sentiment"], 4),
        "sentiment_model": "typeform/distilbert-base-uncased-mnli",
        "sentiment_updated_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        supabase.table("confidence_facts").upsert(payload, on_conflict="product_id").execute()
    except Exception as e:
        logger.error(f"Failed to upsert sentiment for {product_id}: {e}")
        raise

    return {"product_id": product_id, "status": "analyzed", "scores": scores}


# ==============================================================================
# TASKS TO BE ADDED IN SPRINT 1-8
# ==============================================================================

# Sprint 1: Scraping tasks (to be added)
# Sprint 2: Normalization + embedding tasks
# Sprint 3: Identity resolution tasks
# Sprint 5: Wardrobe analysis tasks
# Sprint 7: Review analysis tasks

if __name__ == '__main__':
    app.start()

