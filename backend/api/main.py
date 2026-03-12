"""
AI Stylist – FastAPI Application

Endpoints:
    GET  /health                           Health check
    GET  /api/me                           Current user info
    GET  /api/test-db                      Database connectivity check

    # Visual Search (Sprint 3)
    POST /api/search/by-image              Search catalog by image URL
    GET  /api/search/similar/{product_id}  Find visually similar products

    # Product Catalog (Sprint 3)
    GET  /api/products                     Browse catalog with filters
    GET  /api/products/{product_id}        Single product detail

    # Admin – Identity Resolution (Sprint 3)
    POST /admin/merge-products             Merge two source rows into one golden record
    POST /admin/split-product              Remove a source from a golden record
    POST /admin/exclude                    Add do-not-merge exclusion pair
"""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional, Any

import numpy as np
import faiss
import sentry_sdk
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sentry_sdk.integrations.fastapi import FastApiIntegration
from supabase import create_client, Client

from api.core.secrets import get_secret
from api.routers import products, search
from api.routers import confidence as confidence_router
from api.routers import wardrobe
from api.routers import experience

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sentry
# ---------------------------------------------------------------------------
SENTRY_DSN = get_secret("SENTRY_DSN")
if SENTRY_DSN:
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[FastApiIntegration()],
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_RATE", "0.2")),
        environment=os.getenv("ENVIRONMENT", "development"),
    )

# ---------------------------------------------------------------------------
# App lifespan – load heavy resources once at startup
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load FAISS index + FashionCLIP embedder once at startup."""
    logger.info("🚀 AI Stylist API starting...")

    # Supabase client
    url = get_secret("SUPABASE_URL", required=True)
    key = get_secret("SUPABASE_SERVICE_KEY", required=True)
    app.state.supabase = create_client(url, key)
    logger.info(f"📊 Supabase: {url}")

    # FAISS index
    faiss_path = os.path.join(os.path.dirname(__file__), "..", "ml", "faiss_index.bin")
    ids_path = os.path.join(os.path.dirname(__file__), "..", "ml", "product_ids.npy")
    if os.path.exists(faiss_path) and os.path.exists(ids_path):
        app.state.faiss_index = faiss.read_index(faiss_path)
        app.state.faiss_product_ids = list(np.load(ids_path, allow_pickle=True))
        logger.info(f"🔍 FAISS: {app.state.faiss_index.ntotal} vectors loaded")
    else:
        app.state.faiss_index = None
        app.state.faiss_product_ids = None
        logger.warning("⚠️  FAISS index not found — search endpoints will be degraded")

    # FashionCLIP embedder (for search-by-image)
    try:
        from worker.embedding_generator import FashionCLIPEmbedder
        app.state.embedder = FashionCLIPEmbedder()
        logger.info("🎨 FashionCLIP embedder loaded")
    except Exception as e:
        app.state.embedder = None
        logger.warning(f"⚠️  FashionCLIP not loaded (search/by-image unavailable): {e}")

    logger.info(f"🔐 Sentry: {'✅ Enabled' if SENTRY_DSN else '❌ Disabled'}")
    logger.info("✅ Startup complete")

    yield

    logger.info("👋 AI Stylist API shutting down...")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="AI Stylist API",
    description="Production-ready fashion recommendation API",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins_env = os.getenv("CORS_ALLOWED_ORIGINS")
if cors_origins_env:
    allowed_origins = [o.strip() for o in cors_origins_env.split(",") if o.strip()]
else:
    allowed_origins = [
        "http://localhost:3000",
        "http://localhost:8081",
        "http://localhost:19006",
        "exp://localhost:19000",
    ]

from api.middleware.auth_context import AuthContextMiddleware
from api.middleware.request_context import RequestContextMiddleware
app.add_middleware(AuthContextMiddleware)
app.add_middleware(RequestContextMiddleware)

# ---------------------------------------------------------------------------
# Include routers
# ---------------------------------------------------------------------------
app.include_router(search.router)
app.include_router(products.router)
app.include_router(confidence_router.router)
app.include_router(wardrobe.router)
app.include_router(experience.router)
from api.routers import jobs
app.include_router(jobs.router)
from api.routers import telemetry
app.include_router(telemetry.router, prefix="/api/telemetry")

# Sprint 9: Virtual Try-On (feature-flagged, activate by setting VTON_ENABLED=true)
from api.routers import vton
app.include_router(vton.router)

# Sprint 10: GDPR / Privacy endpoints
from api.routers import gdpr
app.include_router(gdpr.router)

# Sprint 10: Rate limiting middleware
from api.middleware.rate_limiter import RateLimitMiddleware
app.add_middleware(RateLimitMiddleware)

# Keep CORS outermost so even middleware/auth/rate-limit/error responses include
# Access-Control-* headers (important for DELETE + preflight OPTIONS).
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Auth dependency
# ---------------------------------------------------------------------------

async def get_current_user(request: Request):
    """Return authenticated user populated by AuthContextMiddleware."""
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(401, "Authentication required")
    return user


def _require_admin(user: dict[str, Any]) -> None:
    """
    Basic admin guard.
    - In development: allows all authenticated users unless ADMIN_MODE=strict.
    - In strict mode: only users in ADMIN_USER_IDS may access admin routes.
    """
    strict = os.getenv("ADMIN_MODE", "dev").lower() == "strict"
    if not strict:
        return

    allowed = {
        x.strip()
        for x in (os.getenv("ADMIN_USER_IDS", "") or "").split(",")
        if x.strip()
    }
    if not allowed:
        raise HTTPException(403, "Admin access not configured")
    if user.get("id") not in allowed:
        raise HTTPException(403, "Admin access required")


# ---------------------------------------------------------------------------
# Core routes
# ---------------------------------------------------------------------------

@app.get("/health", tags=["system"])
async def health_check():
    """Health check — used by load balancers and CI."""
    faiss_loaded = app.state.faiss_index is not None
    faiss_path = os.path.join(os.path.dirname(__file__), "..", "ml", "faiss_index.bin")
    faiss_updated_at = None
    faiss_age_seconds = None
    faiss_stale = None
    if os.path.exists(faiss_path):
        mtime = os.path.getmtime(faiss_path)
        faiss_updated_at = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
        faiss_age_seconds = int(datetime.now(timezone.utc).timestamp() - mtime)
        max_age_hours = int(os.getenv("FAISS_MAX_AGE_HOURS", "24"))
        faiss_stale = faiss_age_seconds > (max_age_hours * 3600)
    return {
        "status": "ok",
        "service": "ai-stylist-api",
        "version": "1.0.0",
        "faiss_loaded": faiss_loaded,
        "faiss_vectors": app.state.faiss_index.ntotal if faiss_loaded else 0,
        "faiss_updated_at": faiss_updated_at,
        "faiss_age_seconds": faiss_age_seconds,
        "faiss_stale": faiss_stale,
    }


@app.get("/api/me", tags=["auth"])
async def get_me(user=Depends(get_current_user)):
    return {"id": user["id"], "email": user.get("email")}


@app.get("/api/test-db", tags=["system"])
async def test_database(req: Request):
    try:
        result = req.app.state.supabase.table("scrape_sources").select("domain").limit(5).execute()
        return {"status": "connected", "scrapers_configured": len(result.data)}
    except Exception as e:
        raise HTTPException(500, f"Database error: {e}")


# ---------------------------------------------------------------------------
# Admin – Identity Resolution endpoints
# ---------------------------------------------------------------------------

class MergeRequest(BaseModel):
    source_id_a: str
    source_id_b: str


class SplitRequest(BaseModel):
    product_id: str
    source_id: str


class ExcludeRequest(BaseModel):
    source_id_a: str
    source_id_b: str
    reason: str


def _log_admin_action(
    supabase,
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    before: dict,
    after: dict,
    admin_user_id: str,
    metadata: Optional[dict[str, Any]] = None,
):
    try:
        supabase.table("admin_audit_log").insert({
            "admin_user_id": admin_user_id,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "before_state": before,
            "after_state": after,
            "metadata": metadata or {},
        }).execute()
    except Exception as e:
        logger.warning(f"Failed to write audit log: {e}")


@app.post("/admin/merge-products", tags=["admin"])
async def merge_products(req_body: MergeRequest, request: Request, user=Depends(get_current_user)):
    """
    Merge two product_source rows into a single golden record.

    If both sources already have product_ids, the second one's sources
    are re-linked to the first's golden record. Otherwise a new golden
    record is created.
    """
    _require_admin(user)
    supabase = request.app.state.supabase
    from worker.identity_resolver import build_golden_record

    # Fetch both sources
    ids = [req_body.source_id_a, req_body.source_id_b]
    resp = supabase.table("product_sources") \
        .select("id, source, normalized_title, normalized_price, image_urls, embedding, raw_data, product_id") \
        .in_("id", ids) \
        .execute()

    if len(resp.data) < 2:
        raise HTTPException(404, "One or both source IDs not found")

    sources = resp.data
    existing_product_ids = [s["product_id"] for s in sources if s.get("product_id")]

    # Determine target product_id
    target_pid = existing_product_ids[0] if existing_product_ids else None

    if target_pid:
        # Re-link all sources to target_pid
        for s in sources:
            supabase.table("product_sources").update({"product_id": target_pid}).eq("id", s["id"]).execute()
        _log_admin_action(
            supabase, "merge", "product_sources", target_pid,
            {"source_ids": ids}, {"product_id": target_pid},
            admin_user_id=user["id"],
            metadata={"request_id": getattr(request.state, "request_id", None)},
        )
        return {"merged_into": target_pid, "sources": ids}
    else:
        # Build new golden record
        brand = sources[0].get("source", "unknown")
        base_title = sources[0].get("normalized_title", "Unknown Product")
        record = build_golden_record(brand, base_title, sources)
        product_data = {
            "brand": record.brand, "name": record.name, "category": record.category,
            "gender": record.gender, "price": record.price, "currency": record.currency,
            "sizes": record.sizes, "primary_image_url": record.primary_image_url,
            "images": record.images, "primary_embedding": record.primary_embedding,
            "merged_ids": record.merged_ids,
        }
        prod_resp = supabase.table("products").insert(product_data).execute()
        new_pid = prod_resp.data[0]["id"]
        for s in sources:
            supabase.table("product_sources").update({"product_id": new_pid}).eq("id", s["id"]).execute()
        _log_admin_action(
            supabase, "merge_create", "products", new_pid,
            {}, {"source_ids": ids, "product_id": new_pid},
            admin_user_id=user["id"],
            metadata={"request_id": getattr(request.state, "request_id", None)},
        )
        return {"merged_into": new_pid, "sources": ids, "created": True}


@app.post("/admin/split-product", tags=["admin"])
async def split_product(req_body: SplitRequest, request: Request, user=Depends(get_current_user)):
    """
    Remove a product_source from its golden record, unlinking it.

    The source row will have product_id set to NULL so it can be
    re-assigned in a subsequent merge or re-resolve run.
    """
    _require_admin(user)
    supabase = request.app.state.supabase

    # Verify the source belongs to the product
    resp = supabase.table("product_sources") \
        .select("id, product_id") \
        .eq("id", req_body.source_id) \
        .limit(1).execute()

    if not resp.data:
        raise HTTPException(404, "Source not found")

    src = resp.data[0]
    if src.get("product_id") != req_body.product_id:
        raise HTTPException(409, "Source is not linked to that product")

    # Unlink
    supabase.table("product_sources").update({"product_id": None}).eq("id", req_body.source_id).execute()

    # Remove from merged_ids in products table
    prod_resp = supabase.table("products").select("merged_ids").eq("id", req_body.product_id).limit(1).execute()
    if prod_resp.data:
        merged = prod_resp.data[0].get("merged_ids") or []
        merged = [m for m in merged if m != req_body.source_id]
        supabase.table("products").update({"merged_ids": merged}).eq("id", req_body.product_id).execute()

    _log_admin_action(
        supabase, "split", "product_sources", req_body.source_id,
        {"product_id": req_body.product_id}, {"product_id": None},
        admin_user_id=user["id"],
        metadata={"request_id": getattr(request.state, "request_id", None)},
    )
    return {"split": req_body.source_id, "from_product": req_body.product_id}


@app.post("/admin/exclude", tags=["admin"])
async def add_exclusion(req_body: ExcludeRequest, request: Request, user=Depends(get_current_user)):
    """
    Add a do-not-merge exclusion pair to prevent the identity resolver
    from ever grouping these two sources together.
    """
    _require_admin(user)
    supabase = request.app.state.supabase
    try:
        supabase.table("identity_exclusions").insert({
            "product_source_id_a": req_body.source_id_a,
            "product_source_id_b": req_body.source_id_b,
            "reason": req_body.reason,
        }).execute()
    except Exception as e:
        raise HTTPException(409, f"Exclusion already exists or error: {e}")

    _log_admin_action(
        supabase, "exclude", "identity_exclusions", None,
        {}, {"a": req_body.source_id_a, "b": req_body.source_id_b, "reason": req_body.reason},
        admin_user_id=user["id"],
        metadata={"request_id": getattr(request.state, "request_id", None)},
    )
    return {"excluded": [req_body.source_id_a, req_body.source_id_b], "reason": req_body.reason}


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------

@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(status_code=404, content={"error": "Not found", "path": request.url.path})


@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "request_id": request_id},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
