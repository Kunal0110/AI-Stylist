"""
Visual Search API Router

Endpoints:
    POST /api/search/by-image       Search catalog by image URL
    GET  /api/search/similar/{id}   Find products similar to a given product_id
"""

import logging
import os
import time
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, HttpUrl

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/search", tags=["search"])

# FAISS index is loaded once at app startup and injected via app.state
# (see main.py startup handler)


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class SearchFilters(BaseModel):
    gender: Optional[str] = None        # "men" | "women" | "unisex"
    category: Optional[str] = None      # "tops" | "bottoms" | "footwear" …
    brand: Optional[str] = None
    max_price: Optional[float] = None


class ImageSearchRequest(BaseModel):
    image_url: str
    limit: int = 20
    filters: Optional[SearchFilters] = None


class SearchResultItem(BaseModel):
    product_id: str
    source_id: str
    name: str
    brand: str
    similarity: float
    price: Optional[float]
    currency: str = "USD"
    primary_image_url: Optional[str]
    category: Optional[str]
    gender: Optional[str]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _faiss_search(app_state, query_embedding: np.ndarray, k: int = 50):
    """
    Run FAISS approximate nearest neighbour search.
    Returns list of (product_source_id, similarity_score).
    """
    index = getattr(app_state, "faiss_index", None)
    product_ids_map = getattr(app_state, "faiss_product_ids", None)

    if index is None or product_ids_map is None:
        raise HTTPException(500, "FAISS index not loaded. Restart the server.")

    query = query_embedding.reshape(1, -1).astype(np.float32)
    distances, indices = index.search(query, k=k)

    results = []
    for dist, idx in zip(distances[0], indices[0]):
        if idx < 0:
            continue
        src_id = product_ids_map[idx]
        results.append((str(src_id), float(dist)))
    return results


def _fetch_product_details(supabase, source_ids: list) -> dict:
    """
    Fetch product details for a list of product_source IDs.
    Returns dict keyed by source_id.
    """
    if not source_ids:
        return {}

    resp = supabase.table('product_sources') \
        .select('id, product_id, normalized_title, source, normalized_price, '
                'normalized_currency, image_urls') \
        .in_('id', source_ids) \
        .execute()

    by_id = {r['id']: r for r in (resp.data or [])}

    # Also fetch golden record details if available
    product_ids = [r['product_id'] for r in by_id.values() if r.get('product_id')]
    golden = {}
    if product_ids:
        gresp = supabase.table('products') \
            .select('id, name, brand, category, gender, price, currency, primary_image_url') \
            .in_('id', product_ids) \
            .execute()
        golden = {r['id']: r for r in (gresp.data or [])}

    return by_id, golden


def _apply_filters(results, by_id, golden, filters: Optional[SearchFilters]) -> list:
    """Filter FAISS results by gender/category/brand/price."""
    if not filters:
        return results

    filtered = []
    for source_id, similarity in results:
        src = by_id.get(source_id, {})
        pid = src.get('product_id')
        g = golden.get(pid, {}) if pid else {}

        if filters.gender and g.get('gender') not in (filters.gender, 'unisex', None):
            continue
        if filters.category and g.get('category') != filters.category:
            continue
        if filters.brand and src.get('source', '').lower() != filters.brand.lower():
            continue
        price = g.get('price') or src.get('normalized_price')
        if filters.max_price and price and float(price) > filters.max_price:
            continue
        filtered.append((source_id, similarity))

    return filtered


def _build_response(source_ids_with_scores, by_id, golden) -> list[SearchResultItem]:
    items = []
    for source_id, similarity in source_ids_with_scores:
        src = by_id.get(source_id)
        if not src:
            continue
        pid = src.get('product_id')
        g = golden.get(pid, {}) if pid else {}

        imgs = src.get('image_urls') or []
        items.append(SearchResultItem(
            product_id=pid or source_id,
            source_id=source_id,
            name=g.get('name') or src.get('normalized_title') or '',
            brand=g.get('brand') or src.get('source') or '',
            similarity=round(similarity, 4),
            price=g.get('price') or src.get('normalized_price'),
            currency=g.get('currency') or src.get('normalized_currency') or 'USD',
            primary_image_url=g.get('primary_image_url') or (imgs[0] if imgs else None),
            category=g.get('category'),
            gender=g.get('gender'),
        ))
    return items


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/by-image", response_model=list[SearchResultItem])
async def search_by_image(request: ImageSearchRequest, req: "Request"):
    """
    Search the product catalog by supplying an image URL.

    The image is passed through FashionCLIP to generate a 512-d embedding,
    then FAISS finds the nearest neighbours in the product catalog.

    Returns up to `limit` similar products sorted by cosine similarity.
    """
    from fastapi import Request
    t0 = time.time()

    # Generate embedding for the query image
    embedder = getattr(req.app.state, "embedder", None)
    if embedder is None:
        raise HTTPException(503, "Embedding model not loaded")

    result = embedder.generate_embedding_from_url(request.image_url, return_hash=False)
    if not result["success"]:
        raise HTTPException(422, f"Could not process image: {result.get('error', 'unknown error')}")

    query_emb = result["embedding"]  # np.ndarray (512,)

    # FAISS search (fetch 3x limit to allow for filtering)
    k = min(request.limit * 3, 200)
    raw_results = _faiss_search(req.app.state, query_emb, k=k)

    # Fetch details
    source_ids = [sid for sid, _ in raw_results]
    by_id, golden = _fetch_product_details(req.state.supabase, source_ids)

    # Filter + trim
    filtered = _apply_filters(raw_results, by_id, golden, request.filters)
    filtered = filtered[:request.limit]

    response = _build_response(filtered, by_id, golden)
    elapsed_ms = int((time.time() - t0) * 1000)
    logger.info(f"search/by-image → {len(response)} results in {elapsed_ms}ms")
    return response


@router.get("/similar/{product_id}", response_model=list[SearchResultItem])
async def search_similar(
    product_id: str,
    req: "Request",
    limit: int = Query(20, ge=1, le=100),
):
    """
    Find products visually similar to a given product (by product UUID).

    Looks up the product's embedding and runs FAISS nearest-neighbour search.
    Excludes the query product itself from results.
    """
    from fastapi import Request

    supabase = req.state.supabase

    # Fetch embedding for this product (try products table first, then product_sources)
    emb = None
    resp = supabase.table("products").select("primary_embedding").eq("id", product_id).limit(1).execute()
    if resp.data and resp.data[0].get("primary_embedding"):
        emb = resp.data[0]["primary_embedding"]
    else:
        resp = supabase.table("product_sources").select("embedding").eq("id", product_id).limit(1).execute()
        if resp.data and resp.data[0].get("embedding"):
            emb = resp.data[0]["embedding"]

    if not emb:
        raise HTTPException(404, f"Product {product_id} not found or has no embedding")

    if isinstance(emb, str):
        import json
        emb = json.loads(emb)

    query_emb = np.array(emb, dtype=np.float32)

    raw_results = _faiss_search(req.app.state, query_emb, k=limit + 5)
    # Exclude the query product itself
    raw_results = [(sid, score) for sid, score in raw_results if sid != product_id][:limit]

    source_ids = [sid for sid, _ in raw_results]
    by_id, golden = _fetch_product_details(supabase, source_ids)
    return _build_response(raw_results, by_id, golden)
