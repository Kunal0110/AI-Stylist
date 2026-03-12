"""
Products Catalog API Router

Endpoints:
    GET  /api/products                         Browse the product catalog
    GET  /api/products/{product_id}            Fetch a single golden product record
    POST /api/products/{product_id}/track-click  Record affiliate click & return buy URL
"""

import logging
import os
import re
import json
from typing import Optional, Any
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from worker.gender_inference import infer_gender
from worker.category_taxonomy import (
    expand_category_terms,
    category_match,
    category_exclusion,
    canonicalize_category,
    infer_category as infer_canonical_category,
    canonical_categories,
    is_family_category,
    family_children,
)
from worker.category_intent import CategoryIntentClassifier
from api.routers._product_display_enrichment import (
    enrich_product_cards,
    build_review_confidence_summary,
    build_pros_watchouts,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/products", tags=["products"])
LIVE_WEB_RETRIEVAL_ENABLED = os.getenv("LIVE_WEB_RETRIEVAL_ENABLED", "true").lower() == "true"

_INTENT_CLIENT = None
_INTENT_LLM_ENABLED = os.getenv("CATEGORY_INTENT_LLM_ENABLED", "true").lower() == "true"
_INTENT_MODEL = os.getenv("CATEGORY_INTENT_MODEL", "gpt-4o-mini")

CATEGORY_SYNONYMS: dict[str, list[str]] = {
    "pants": ["pant", "trouser", "trousers", "slacks", "chino", "chinos", "bottom", "bottoms", "jeans", "jean"],
    "shirt": ["shirts", "top", "tops", "tee", "t-shirt", "tshirt", "blouse", "buttondown", "button-down"],
    "jacket": ["jackets", "coat", "coats", "outerwear", "blazer", "hoodie"],
    "shoe": ["shoes", "sneaker", "sneakers", "footwear", "loafer", "heels", "boot", "boots", "sandals"],
    "sock": ["socks", "hosiery", "ankle sock", "crew sock"],
    "dress": ["dresses", "gown"],
    "skirt": ["skirts"],
    "sweater": ["sweaters", "knitwear", "pullover", "cardigan"],
}

NEGATIVE_TERMS_BY_INTENT: dict[str, set[str]] = {
    "pants": {"short", "shorts"},
}


def _as_optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip()
        return s or None
    return None


def _as_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _normalize_tokens(text: str) -> list[str]:
    tokens = [t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if t]
    out: list[str] = []
    for t in tokens:
        if t.endswith("ies") and len(t) > 3:
            out.append(t[:-3] + "y")
        elif t.endswith("es") and len(t) > 3:
            out.append(t[:-2])
        elif t.endswith("s") and len(t) > 3:
            out.append(t[:-1])
        out.append(t)
    return list(dict.fromkeys(out))


def _expand_terms(category: str, query: Optional[str]) -> set[str]:
    expanded = set(expand_category_terms(category, query))

    # Optional LLM expansion for intent understanding.
    if _INTENT_LLM_ENABLED and os.getenv("OPENAI_API_KEY"):
        try:
            global _INTENT_CLIENT
            if _INTENT_CLIENT is None:
                from openai import OpenAI
                _INTENT_CLIENT = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            prompt = (
                "Return strict JSON: {\"aliases\":[...]} with <=10 normalized fashion category aliases.\n"
                f"Input category: {category}\n"
                f"Input query: {query or ''}"
            )
            if hasattr(_INTENT_CLIENT, "responses"):
                resp = _INTENT_CLIENT.responses.create(
                    model=_INTENT_MODEL,
                    input=prompt,
                    max_output_tokens=120,
                )
                text = (getattr(resp, "output_text", "") or "").strip()
            else:
                chat = _INTENT_CLIENT.chat.completions.create(
                    model=_INTENT_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    max_tokens=120,
                )
                text = (chat.choices[0].message.content or "").strip() if chat.choices else ""
            if text:
                if "```" in text:
                    text = text.replace("```json", "").replace("```", "").strip()
                parsed = json.loads(text)
                aliases = parsed.get("aliases") or []
                for alias in aliases:
                    expanded.update(_normalize_tokens(str(alias)))
        except Exception as e:
            logger.info(f"category intent LLM expansion skipped: {e}")

    return expanded


def _category_match(requested_category: str, row_category: str, row_name: str, query: Optional[str]) -> bool:
    return category_match(
        requested_category=requested_category,
        row_category=row_category,
        row_name=row_name,
        extra_query=query,
    )


def _strong_uncategorized_match(
    requested_category: str,
    row_category: str,
    row_name: str,
    query: Optional[str],
) -> bool:
    """
    Guardrail for rows inferred as generic `apparel`.
    We only allow fallback matching when there is strong lexical evidence.
    """
    hay_tokens = set(_normalize_tokens(f"{row_category} {row_name}"))
    terms = set(expand_category_terms(requested_category, query))
    # Remove overly broad generic terms.
    terms -= {"apparel", "clothing", "wear", "fashion", "item", "items"}
    if not terms:
        return False
    positives = len([t for t in terms if t in hay_tokens])
    # Require stronger evidence for high-precision categories.
    strict_categories = {
        "activewear",
        "swimwear",
        "underwear",
        "bags",
        "hats",
        "socks",
        "belts",
        "jumpsuits",
        "dresses",
        "skirts",
        "shorts",
        "pants",
        "jeans",
        "tshirts",
        "shirts",
    }
    if requested_category in strict_categories:
        return positives >= 2
    return positives >= 1


def _gender_match(row_gender: str, requested_gender: str | None) -> bool:
    if not requested_gender:
        return True
    rg = (row_gender or "").strip().lower()
    req = requested_gender.strip().lower()
    if not rg:
        return False
    if req in {"male", "men", "man"}:
        return rg in {"male", "men", "man", "unisex"}
    if req in {"female", "women", "woman"}:
        return rg in {"female", "women", "woman", "unisex"}
    if req == "unisex":
        return rg == "unisex"
    return True


def _user_gender_from_request(req: Request) -> Optional[str]:
    user = getattr(req.state, "user", None) or {}
    metadata = user.get("user_metadata") if isinstance(user, dict) else None
    value = None
    if isinstance(metadata, dict):
        value = metadata.get("gender")
    if not value and isinstance(user, dict):
        value = user.get("gender")
    if not value:
        return None
    s = str(value).strip().lower()
    if s in {"male", "men", "man"}:
        return "male"
    if s in {"female", "women", "woman"}:
        return "female"
    if s == "unisex":
        return "unisex"
    return None


def _infer_row_gender(row: dict[str, Any]) -> str:
    raw = row.get("raw_data") if isinstance(row.get("raw_data"), dict) else {}
    return infer_gender(
        raw_data=raw,
        normalized_title=(row.get("name") or ""),
        canonical_url=(row.get("canonical_url") or ""),
        source=(row.get("brand") or row.get("source") or ""),
    )


def _effective_row_gender(row: dict[str, Any]) -> Optional[str]:
    override = str(row.get("gender_override") or "").strip().lower()
    if override:
        return override
    stored = str(row.get("gender") or "").strip().lower()
    if stored:
        return stored
    inferred = (_infer_row_gender(row) or "").strip().lower()
    if inferred == "men":
        return "male"
    if inferred == "women":
        return "female"
    if inferred == "unisex":
        return "unisex"
    return None


def _effective_row_category(row: dict[str, Any]) -> Optional[str]:
    raw = row.get("category_override") or row.get("category")
    return infer_canonical_category(name=row.get("name"), raw_category=raw)


def _measurement_confidence_label(score: Optional[float]) -> tuple[str, str]:
    s = float(score or 0)
    if s >= 0.85:
        return ("High", "Based on strong measurement data and fit signals.")
    if s >= 0.6:
        return ("Medium", "Based on estimated measurements and brand fit signals.")
    if s > 0:
        return ("Low", "Limited fit data is available for this item.")
    return ("Unknown", "We do not have enough fit data for this item yet.")


def _review_summary_from_rows(rows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not rows:
        return None
    rating_values = [float(r.get("rating")) for r in rows if r.get("rating") is not None]
    avg_rating = round(sum(rating_values) / len(rating_values), 2) if rating_values else None
    true_to_size = sum(1 for r in rows if r.get("true_to_size"))
    runs_small = sum(1 for r in rows if r.get("runs_small"))
    runs_large = sum(1 for r in rows if r.get("runs_large"))
    fitted = sum(1 for r in rows if r.get("fitted"))
    relaxed = sum(1 for r in rows if r.get("relaxed"))
    oversized = sum(1 for r in rows if r.get("oversized"))

    fit_notes: list[str] = []
    total = len(rows)
    if total:
        if true_to_size / total >= 0.45:
            fit_notes.append("Most shoppers say it fits true to size.")
        if runs_small / total >= 0.25:
            fit_notes.append("Some shoppers report it runs small.")
        if runs_large / total >= 0.25:
            fit_notes.append("Some shoppers report it runs large.")
        if relaxed / total >= 0.25:
            fit_notes.append("Reviews often describe the fit as relaxed.")
        elif fitted / total >= 0.25:
            fit_notes.append("Reviews often describe the fit as more fitted.")
        elif oversized / total >= 0.2:
            fit_notes.append("Reviews often describe the fit as oversized.")

    return {
        "review_count": total,
        "average_rating": avg_rating,
        "fit_signals": {
            "true_to_size": true_to_size,
            "runs_small": runs_small,
            "runs_large": runs_large,
            "fitted": fitted,
            "relaxed": relaxed,
            "oversized": oversized,
        },
        "summary_lines": fit_notes[:3],
    }


def _domain(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        host = urlparse(url).netloc or ""
        return host.lower() or None
    except Exception:
        return None


def _parse_ts(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except Exception:
        return None


def _is_stale(ts: Optional[str], *, threshold_hours: int = 24) -> bool:
    dt = _parse_ts(ts)
    if not dt:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() > threshold_hours * 3600


def _user_measurements_from_request(req: Request) -> Optional[dict[str, Any]]:
    user = getattr(req.state, "user", None) or {}
    user_id = user.get("id") if isinstance(user, dict) else None
    if not user_id:
        return None
    supabase = req.state.supabase
    try:
        rows = (
            supabase.table("user_measurements")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
            .data
            or []
        )
        return rows[0] if rows else None
    except Exception:
        return None


def _parse_measurements_map(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in value.items():
        try:
            out[str(k).lower()] = float(v)
        except Exception:
            continue
    return out


def _category_family_for_sizing(category: Optional[str]) -> str:
    c = (category or "").strip().lower()
    if c in {"pants", "jeans", "shorts", "skirts", "leggings", "bottoms"}:
        return "bottoms"
    if c in {"tshirts", "shirts", "polos", "sweaters", "hoodies", "tops", "vests"}:
        return "tops"
    if c in {"jackets", "coats", "blazers", "outerwear"}:
        return "outerwear"
    return c or "unknown"


def _size_anchor_candidates(category: Optional[str], user_measurements: dict[str, Any]) -> list[tuple[str, float]]:
    cat = _category_family_for_sizing(category)
    pairs: list[tuple[str, Any]]
    if cat == "bottoms":
        pairs = [("waist", user_measurements.get("waist")), ("hips", user_measurements.get("hips")), ("inseam", user_measurements.get("inseam"))]
    elif cat in {"tops", "outerwear"}:
        pairs = [("chest", user_measurements.get("chest")), ("shoulder_width", user_measurements.get("shoulder_width"))]
    else:
        pairs = [("chest", user_measurements.get("chest")), ("waist", user_measurements.get("waist")), ("hips", user_measurements.get("hips"))]
    out = []
    for k, v in pairs:
        try:
            if v is not None:
                out.append((k, float(v)))
        except Exception:
            continue
    return out


def _score_size_row(row_measurements: dict[str, float], anchors: list[tuple[str, float]], fit_preference: Optional[str] = None) -> tuple[float, list[str]]:
    if not anchors:
        return (999.0, [])
    errs: list[float] = []
    used: list[str] = []
    aliases = {"shoulder_width": ["shoulder_width", "shoulder", "shoulders"]}
    for key, user_val in anchors:
        cand_keys = aliases.get(key, [key])
        found = None
        for ck in cand_keys:
            if ck in row_measurements:
                found = row_measurements[ck]
                break
        if found is None:
            continue
        if user_val <= 0:
            continue
        delta = (found - user_val) / max(user_val, 1.0)
        pref = (fit_preference or "").strip().lower()
        if pref in {"relaxed", "oversized", "loose"}:
            weighted = abs(delta) * (0.85 if delta >= 0 else 1.3)
        elif pref in {"slim", "fitted", "tailored"}:
            weighted = abs(delta) * (0.85 if delta <= 0 else 1.2)
        else:
            weighted = abs(delta)
        errs.append(weighted)
        used.append(key)
    if not errs:
        return (999.0, [])
    return (sum(errs) / len(errs), used)


def _fit_preference_for_category(fit_profile: Optional[dict[str, Any]], category: Optional[str]) -> Optional[str]:
    if not isinstance(fit_profile, dict):
        return None
    family = _category_family(category)
    if family == "tops":
        value = fit_profile.get("preferred_fit_tops")
    elif family == "bottoms":
        value = fit_profile.get("preferred_fit_bottoms")
    elif family == "outerwear":
        value = fit_profile.get("preferred_fit_outerwear")
    else:
        ideal_fit = fit_profile.get("ideal_fit")
        value = ideal_fit.get(family) if isinstance(ideal_fit, dict) else None
    return str(value).strip().lower() or None if value else None


def _recommend_size_from_product_measurements(
    product_measurements_rows: list[dict[str, Any]],
    user_measurements: Optional[dict[str, Any]],
    category: Optional[str],
    fit_preference: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if not user_measurements or not product_measurements_rows:
        return None
    anchors = _size_anchor_candidates(category, user_measurements)
    if not anchors:
        return None
    best: Optional[dict[str, Any]] = None
    best_score = 999.0
    best_used: list[str] = []
    for row in product_measurements_rows:
        mm = _parse_measurements_map(row.get("measurements"))
        score, used = _score_size_row(mm, anchors, fit_preference)
        if score < best_score:
            best_score, best, best_used = score, row, used
    if not best or best_score >= 999:
        return None
    conf = max(0.3, min(0.95, 1.0 - best_score))
    label = "High" if conf >= 0.8 else ("Medium" if conf >= 0.6 else "Low")
    return {
        "recommended_size": best.get("size"),
        "confidence": round(conf, 2),
        "confidence_label": label,
        "confidence_reasons": [
            {"label": "Sizing source", "detail": "Matched against this product's size measurements."},
            {"label": "Measurements used", "detail": f"Used {', '.join(best_used)}." if best_used else "Used available body measurements."},
        ],
        "sizing_confidence_source": "Brand chart / product measurements",
        "source_type": "brand_chart",
    }


def _recommend_size_from_measurements_truth(
    size_data: Any,
    user_measurements: Optional[dict[str, Any]],
    category: Optional[str],
    fit_preference: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if not user_measurements or not isinstance(size_data, dict):
        return None
    anchors = _size_anchor_candidates(category, user_measurements)
    if not anchors:
        return None
    best_size = None
    best_score = 999.0
    best_used: list[str] = []
    for size, m in size_data.items():
        mm = _parse_measurements_map(m)
        score, used = _score_size_row(mm, anchors, fit_preference)
        if score < best_score:
            best_score = score
            best_size = size
            best_used = used
    if not best_size or best_score >= 999:
        return None
    conf = max(0.25, min(0.9, 0.9 - best_score))
    label = "High" if conf >= 0.8 else ("Medium" if conf >= 0.6 else "Low")
    return {
        "recommended_size": str(best_size),
        "confidence": round(conf, 2),
        "confidence_label": label,
        "confidence_reasons": [
            {"label": "Sizing source", "detail": "Matched against the brand's size chart."},
            {"label": "Measurements used", "detail": f"Used {', '.join(best_used)}." if best_used else "Used available body measurements."},
        ],
        "sizing_confidence_source": "Brand size chart",
        "source_type": "brand_chart",
    }


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class ConfidenceWhyItem(BaseModel):
    label: str
    detail: str


class ProductConfidenceSummary(BaseModel):
    fit_confidence_score: Optional[float] = None
    fit_confidence_label: Optional[str] = None
    fit_confidence_reasons: list[ConfidenceWhyItem] = []
    return_flexibility_label: Optional[str] = None
    return_flexibility_reasons: list[ConfidenceWhyItem] = []
    badges: list[str] = []


class ProductReviewSummary(BaseModel):
    review_count: int
    average_rating: Optional[float] = None
    fit_signals: dict[str, int] = {}
    summary_lines: list[str] = []

class ProductSummary(BaseModel):
    product_id: str
    name: str
    brand: str
    category: Optional[str]
    gender: Optional[str]
    price: Optional[float]
    currency: str = "USD"
    primary_image_url: Optional[str]
    source_url: Optional[str]        # the brand's product page (for affiliate link)
    source_count: Optional[int]      # number of variants/sources merged
    source_type: str = "catalog"     # catalog | live_web
    buy_url: Optional[str] = None
    data_embedding: Optional[list[float]] = None
    image_embedding: Optional[list[float]] = None
    style_tags: Optional[list[str]] = None
    fabric_tags: Optional[list[str]] = None
    occasion_tags: Optional[list[str]] = None
    color_theory_tags: Optional[list[str]] = None


class ProductDetail(ProductSummary):
    images: list[str] = []
    sizes: list[str] = []
    description: Optional[str]
    variant_source_ids: list[str] = []
    confidence_summary: Optional[ProductConfidenceSummary] = None
    review_summary: Optional[ProductReviewSummary] = None
    availability_summary: Optional[dict[str, Any]] = None
    price_change_summary: Optional[dict[str, Any]] = None
    review_confidence_summary: Optional[dict[str, Any]] = None
    price_history_series: list[dict[str, Any]] = []
    provenance_summary: Optional[dict[str, Any]] = None
    same_brand_alternatives: list[dict[str, Any]] = []
    similar_color_alternatives: list[dict[str, Any]] = []
    pros_watchouts: Optional[dict[str, Any]] = None
    variant_size_matrix: list[dict[str, Any]] = []
    size_recommendation_by_brand_chart: Optional[dict[str, Any]] = None
    sizing_confidence_source_label: Optional[str] = None


class CategoryBrowseResponse(BaseModel):
    category: str
    brand: Optional[str] = None
    query: Optional[str] = None
    total: int
    items: list[ProductSummary]


class CategoriesResponse(BaseModel):
    categories: list[str]
    discovered: list[str]
    suggested: list[str]


class TrackClickResponse(BaseModel):
    click_id: str
    buy_url: str             # URL to open in new tab (brand's product page)
    affiliate_tagged: bool   # True if we appended an affiliate param


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("", response_model=dict)
async def list_products(
    req: Request,
    brand: Optional[str] = Query(None, description="Filter by brand name"),
    gender: Optional[str] = Query(None, description="Filter: men | women | unisex"),
    category: Optional[str] = Query(None, description="Filter: tops | bottoms | footwear …"),
    max_price: Optional[float] = Query(None, description="Maximum price"),
    search: Optional[str] = Query(None, description="Full-text search on name/brand"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """
    Browse the product catalog (golden records from the `products` table).

    Supports filtering by brand, gender, category, and max_price.
    Returns paginated results with total count for infinite scroll.
    """
    supabase = req.state.supabase

    query = supabase.table("products") \
        .select("id, name, brand, category, gender, gender_override, category_override, price, currency, "
                "primary_image_url, merged_ids", count="exact")

    if brand:
        query = query.ilike("brand", f"%{brand}%")
    effective_gender = (gender or _user_gender_from_request(req) or "").strip().lower() or None
    if effective_gender:
        # fetch broader slice and filter in Python to support male/female + unisex semantics
        pass
    if category:
        query = query.eq("category", category)
    if max_price is not None:
        query = query.lte("price", max_price)
    if search:
        search_term = search.lower()
        # Naive stemming: if user searches "shirts", we look for "shirt"
        if search_term.endswith("s") and not search_term.endswith("ss"):
            search_term = search_term[:-1]
        elif search_term.endswith("es"):
            search_term = search_term[:-2]
            
        try:
            query = query.or_(f"name.ilike.%{search_term}%,brand.ilike.%{search_term}%")
        except Exception:
            # Fallback syntax just in case
            query = query.ilike("brand", f"%{search_term}%")

    resp = query.order("brand").range(offset, offset + max(limit * 4, limit) - 1).execute()

    items = []
    for r in (resp.data or []):
        row_gender = (_effective_row_gender(r) or "").strip().lower()
        if effective_gender and not _gender_match(row_gender, effective_gender):
            continue
        items.append(ProductSummary(
            product_id=r["id"],
            name=r["name"],
            brand=r["brand"],
            category=_effective_row_category(r),
            gender=row_gender or None,
            price=r.get("price"),
            currency=r.get("currency") or "USD",
            primary_image_url=r.get("primary_image_url"),
            source_url=None,   # fetched on detail view only
            source_count=len(r.get("merged_ids") or []),
        ))
        if len(items) >= limit:
            break

    return {
        "total": len(items) if effective_gender else (resp.count or len(items)),
        "offset": offset,
        "limit": limit,
        "items": [i.model_dump() for i in items],
    }


@router.get("/{product_id}", response_model=ProductDetail)
async def get_product(product_id: str, req: Request):
    """
    Fetch full details of a single golden product record,
    including all image URLs, sizes, and merged source IDs.
    """
    supabase = req.state.supabase

    resp = supabase.table("products") \
        .select("id, name, brand, category, category_override, gender, gender_override, "
                "price, currency, description, primary_image_url, source_url, images, sizes, merged_ids") \
        .eq("id", product_id) \
        .limit(1) \
        .execute()

    if not resp.data:
        raise HTTPException(404, f"Product {product_id} not found")

    r = resp.data[0]
    style = {}
    try:
        style = (
            supabase.table("product_style_attributes")
            .select("style_tags,fabric_tags,occasion_tags,color_theory_tags")
            .eq("product_id", product_id)
            .limit(1)
            .execute()
            .data
            or [{}]
        )[0]
    except Exception:
        style = {}
    confidence_summary = None
    try:
        cf = (
            supabase.table("confidence_facts")
            .select("measurement_reliability,measurement_source,return_summary")
            .eq("product_id", product_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        if cf:
            row = cf[0] or {}
            fit_score = row.get("measurement_reliability")
            fit_label, fit_label_detail = _measurement_confidence_label(fit_score)
            fit_reasons = []
            if fit_score is not None:
                fit_reasons.append(ConfidenceWhyItem(label="Fit data quality", detail=fit_label_detail))
                src = row.get("measurement_source")
                if src:
                    fit_reasons.append(ConfidenceWhyItem(label="How this was estimated", detail=f"Calculated from measurement and fit signals ({src})."))
            rs = row.get("return_summary") or {}
            return_label = None
            return_reasons: list[ConfidenceWhyItem] = []
            if rs:
                tl = str(rs.get("traffic_light") or "gray").lower()
                if tl == "green":
                    return_label = "Easy returns"
                elif tl == "yellow":
                    return_label = "Standard returns"
                elif tl == "red":
                    return_label = "Final sale risk"
                else:
                    return_label = "Return details unavailable"
                days = rs.get("return_window_days")
                if days:
                    return_reasons.append(ConfidenceWhyItem(label="Return window", detail=f"{days}-day return window"))
                if rs.get("free_returns"):
                    return_reasons.append(ConfidenceWhyItem(label="Return shipping", detail="Free returns available"))
                if rs.get("final_sale"):
                    return_reasons.append(ConfidenceWhyItem(label="Final sale", detail="This item may not be returnable"))
            badges: list[str] = []
            if fit_score is not None:
                if float(fit_score) >= 0.85:
                    badges.append("Strong fit guidance")
                elif float(fit_score) >= 0.6:
                    badges.append("Estimated fit guidance")
            if rs:
                if rs.get("free_returns"):
                    badges.append("Easy returns")
                elif rs.get("final_sale"):
                    badges.append("Final sale")
            confidence_summary = ProductConfidenceSummary(
                fit_confidence_score=fit_score,
                fit_confidence_label=fit_label if fit_score is not None else None,
                fit_confidence_reasons=fit_reasons,
                return_flexibility_label=return_label,
                return_flexibility_reasons=return_reasons,
                badges=badges,
            )
    except Exception:
        confidence_summary = None

    review_summary = None
    try:
        source_ids = r.get("merged_ids") or []
        if source_ids:
            review_rows = (
                supabase.table("product_reviews")
                .select("rating,true_to_size,runs_small,runs_large,fitted,relaxed,oversized")
                .in_("product_source_id", source_ids[:50])
                .limit(250)
                .execute()
                .data
                or []
            )
            parsed_summary = _review_summary_from_rows(review_rows)
            if parsed_summary:
                review_summary = ProductReviewSummary(**parsed_summary)
    except Exception:
        review_summary = None
    payload = ProductDetail(
        product_id=r["id"],
        name=r["name"],
        brand=r["brand"],
        category=_effective_row_category(r),
        gender=_effective_row_gender(r),
        price=r.get("price"),
        currency=r.get("currency") or "USD",
        primary_image_url=r.get("primary_image_url"),
        source_url=r.get("source_url"),
        images=r.get("images") or [],
        sizes=r.get("sizes") or [],
        description=r.get("description"),
        source_count=len(r.get("merged_ids") or []),
        variant_source_ids=r.get("merged_ids") or [],
        style_tags=style.get("style_tags") or [],
        fabric_tags=style.get("fabric_tags") or [],
        occasion_tags=style.get("occasion_tags") or [],
        color_theory_tags=style.get("color_theory_tags") or [],
        confidence_summary=confidence_summary,
        review_summary=review_summary,
    )
    try:
        enriched = enrich_product_cards(supabase, [payload.model_dump()])
        if enriched:
            row = enriched[0]
            payload.availability_summary = row.get("availability_summary")
            payload.price_change_summary = row.get("price_change_summary")
            payload.review_confidence_summary = row.get("review_confidence_summary")
            payload.pros_watchouts = row.get("pros_watchouts")
    except Exception:
        pass

    # Ensure stale stock metadata is explicit on detail payload.
    try:
        if payload.availability_summary and payload.availability_summary.get("last_checked_at"):
            last_checked_at = payload.availability_summary.get("last_checked_at")
            payload.availability_summary["is_stale"] = bool(payload.availability_summary.get("is_stale")) or _is_stale(last_checked_at)
            payload.availability_summary["stale_threshold_hours"] = payload.availability_summary.get("stale_threshold_hours") or 24
            payload.availability_summary["freshness_label"] = (
                "May be stale" if payload.availability_summary.get("is_stale") else "Fresh stock check"
            )
    except Exception:
        pass

    # Variant-level size matrix + product measurements.
    product_measurements_rows: list[dict[str, Any]] = []
    try:
        product_measurements_rows = (
            supabase.table("product_measurements")
            .select("size,measurements,source,confidence,model_version")
            .eq("product_id", product_id)
            .order("size")
            .execute()
            .data
            or []
        )
    except Exception:
        product_measurements_rows = []
    try:
        variant_rows = (
            supabase.table("product_variants")
            .select("id,size,color,price,currency,in_stock,attributes")
            .eq("product_id", product_id)
            .order("size")
            .limit(200)
            .execute()
            .data
            or []
        )
    except Exception:
        variant_rows = []
    by_size_measurements = {str(x.get("size")): x for x in product_measurements_rows if x.get("size")}
    merged_sizes = list(dict.fromkeys([str(v.get("size")) for v in variant_rows if v.get("size")] + [str(m.get("size")) for m in product_measurements_rows if m.get("size")]))
    payload.variant_size_matrix = []
    for size in merged_sizes[:30]:
        v_matches = [v for v in variant_rows if str(v.get("size")) == size]
        m = by_size_measurements.get(size) or {}
        payload.variant_size_matrix.append({
            "size": size,
            "in_stock": any(bool(v.get("in_stock")) for v in v_matches) if v_matches else None,
            "price": next((v.get("price") for v in v_matches if v.get("price") is not None), None),
            "currency": next((v.get("currency") for v in v_matches if v.get("currency")), None) or payload.currency,
            "colors": list(dict.fromkeys([str(v.get("color")) for v in v_matches if v.get("color")])),
            "measurements": m.get("measurements") or None,
            "measurement_source": m.get("source"),
            "measurement_confidence": m.get("confidence"),
        })

    # Brand-chart / product-measurements size recommendation for current user (if signed in and measurements exist).
    user_measurements = _user_measurements_from_request(req)
    fit_profile = None
    try:
        user_id = _user_id_from_request(req)
    except Exception:
        user_id = None
    if user_id:
        try:
            fit_rows = (
                supabase.table("user_fit_profiles")
                .select("*")
                .eq("user_id", user_id)
                .limit(1)
                .execute()
                .data
                or []
            )
            fit_profile = fit_rows[0] if fit_rows else None
        except Exception:
            fit_profile = None
    fit_preference = _fit_preference_for_category(fit_profile, payload.category)
    size_by_chart = _recommend_size_from_product_measurements(product_measurements_rows, user_measurements, payload.category, fit_preference)
    if not size_by_chart:
        try:
            truth_gender = (_user_gender_from_request(req) or payload.gender or "unisex")
            truth_rows = (
                supabase.table("measurements_truth")
                .select("size_data,brand,category,gender,region,confidence_score,verified_at")
                .ilike("brand", str(payload.brand or ""))
                .limit(20)
                .execute()
                .data
                or []
            )
            truth_match = None
            wanted_cat = (payload.category or "").lower()
            for row in truth_rows:
                row_cat = infer_canonical_category(name=None, raw_category=row.get("category")) or str(row.get("category") or "").lower()
                row_gender = str(row.get("gender") or "").lower()
                if wanted_cat and row_cat and row_cat != wanted_cat:
                    continue
                if truth_gender in {"male", "female"} and row_gender not in {truth_gender, "unisex"}:
                    continue
                truth_match = row
                break
            if truth_match:
                size_by_chart = _recommend_size_from_measurements_truth(truth_match.get("size_data"), user_measurements, payload.category, fit_preference)
                if size_by_chart:
                    size_by_chart["chart_metadata"] = {
                        "brand": truth_match.get("brand"),
                        "region": truth_match.get("region") or "US",
                        "gender": truth_match.get("gender"),
                        "chart_confidence": truth_match.get("confidence_score"),
                        "verified_at": truth_match.get("verified_at"),
                    }
        except Exception:
            size_by_chart = None
    payload.size_recommendation_by_brand_chart = size_by_chart
    payload.sizing_confidence_source_label = (
        (size_by_chart or {}).get("sizing_confidence_source")
        or ("Estimated from your profile" if payload.confidence_summary and payload.confidence_summary.fit_confidence_score is not None else None)
    )

    # Price history series for drawer sparkline.
    try:
        hist_rows = (
            supabase.table("product_price_history")
            .select("price,currency,observed_at")
            .eq("product_id", product_id)
            .order("observed_at")
            .limit(40)
            .execute()
            .data
            or []
        )
        payload.price_history_series = [
            {"price": float(x["price"]), "currency": x.get("currency") or payload.currency, "observed_at": x.get("observed_at")}
            for x in hist_rows
            if x.get("price") is not None
        ]
    except Exception:
        payload.price_history_series = []

    # Provenance summary from merged source rows.
    source_rows: list[dict[str, Any]] = []
    try:
        merged_ids = (r.get("merged_ids") or [])[:100]
        if merged_ids:
            source_rows = (
                supabase.table("product_sources")
                .select("id,source,canonical_url,normalized_color")
                .in_("id", merged_ids)
                .limit(100)
                .execute()
                .data
                or []
            )
    except Exception:
        source_rows = []
    source_domains = sorted({d for d in (_domain(x.get("canonical_url")) for x in source_rows) if d})
    source_brands = sorted({str(x.get("source")) for x in source_rows if x.get("source")})
    buy_domain = _domain(payload.source_url)
    payload.provenance_summary = {
        "source_type": "catalog",
        "source_count": payload.source_count or len(source_rows),
        "source_domains": source_domains[:8],
        "source_brands": source_brands[:8],
        "buy_url_domain": buy_domain,
        "seller_label": "Brand site" if buy_domain and (payload.brand or "").lower().replace(" ", "") in buy_domain.replace(".", "") else ("Catalog source" if payload.source_url else "No direct seller link"),
        "has_affiliate_feed_match": False,
    }
    try:
        aff = (
            supabase.table("affiliate_feed_offers")
            .select("network,retailer,product_url")
            .ilike("retailer", f"%{payload.brand}%")
            .limit(3)
            .execute()
            .data
            or []
        )
        if aff:
            payload.provenance_summary["has_affiliate_feed_match"] = True
            payload.provenance_summary["affiliate_networks"] = list(dict.fromkeys([str(a.get("network")) for a in aff if a.get("network")]))
    except Exception:
        pass

    # Similar colors + same brand alternatives mini-sections.
    def _compact_alt(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for x in rows:
            out.append({
                "product_id": x.get("id"),
                "name": x.get("name"),
                "brand": x.get("brand"),
                "category": x.get("category_override") or x.get("category"),
                "gender": x.get("gender_override") or x.get("gender"),
                "price": x.get("price"),
                "currency": x.get("currency") or "USD",
                "primary_image_url": x.get("primary_image_url"),
                "source_url": x.get("source_url"),
                "source_type": "catalog",
            })
        return out

    try:
        same_brand_rows = (
            supabase.table("products")
            .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
            .ilike("brand", str(payload.brand or ""))
            .neq("id", product_id)
            .limit(12)
            .execute()
            .data
            or []
        )
        if payload.category:
            same_brand_rows = [x for x in same_brand_rows if (_effective_row_category(x) or "") == (payload.category or "")]
        payload.same_brand_alternatives = _compact_alt(same_brand_rows[:6])
    except Exception:
        payload.same_brand_alternatives = []

    try:
        normalized_color = next((str(x.get("normalized_color")).lower() for x in source_rows if x.get("normalized_color")), None)
        similar_rows: list[dict[str, Any]] = []
        if normalized_color:
            color_source_rows = (
                supabase.table("product_sources")
                .select("product_id,normalized_color")
                .eq("normalized_color", normalized_color)
                .not_.is_("product_id", "null")
                .limit(80)
                .execute()
                .data
                or []
            )
            candidate_ids = list(dict.fromkeys([str(x.get("product_id")) for x in color_source_rows if x.get("product_id") and str(x.get("product_id")) != product_id]))
            if candidate_ids:
                similar_rows = (
                    supabase.table("products")
                    .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
                    .in_("id", candidate_ids[:30])
                    .limit(30)
                    .execute()
                    .data
                    or []
                )
                if payload.category:
                    similar_rows = [x for x in similar_rows if (_effective_row_category(x) or "") == (payload.category or "")]
        payload.similar_color_alternatives = _compact_alt(similar_rows[:6])
    except Exception:
        payload.similar_color_alternatives = []

    # Backfill review confidence/pros-watchouts if enrichment missed it.
    try:
        if payload.review_summary and not payload.review_confidence_summary:
            payload.review_confidence_summary = build_review_confidence_summary(payload.review_summary.model_dump())
        if not payload.pros_watchouts:
            cs = payload.confidence_summary.model_dump() if payload.confidence_summary else None
            rs = payload.review_summary.model_dump() if payload.review_summary else None
            payload.pros_watchouts = build_pros_watchouts(cs, rs, payload.availability_summary)
    except Exception:
        pass
    return payload


@router.get("/meta/categories", response_model=CategoriesResponse)
async def list_categories(req: Request, limit: int = Query(3000, ge=50, le=10000)):
    """
    Returns a broad category list for UI selection:
    - discovered: from embedded catalog data
    - suggested: full taxonomy categories
    - categories: merged unique union
    """
    supabase = req.state.supabase
    discovered: set[str] = set()

    # From products (golden records)
    try:
        p = (
            supabase.table("products")
            .select("name,category")
            .limit(limit)
            .execute()
        )
        for row in (p.data or []):
            cat = infer_canonical_category(name=row.get("name"), raw_category=row.get("category"))
            if cat:
                discovered.add(cat)
    except Exception:
        pass

    # From embedded source rows (if available, broadens categories learned from embeddings).
    try:
        s = (
            supabase.table("product_sources")
            .select("normalized_title,raw_data")
            .not_.is_("embedding", "null")
            .limit(min(1500, limit))
            .execute()
        )
        for row in (s.data or []):
            raw = row.get("raw_data") if isinstance(row.get("raw_data"), dict) else {}
            raw_cat = raw.get("product_type") or raw.get("category")
            cat = infer_canonical_category(name=row.get("normalized_title"), raw_category=raw_cat)
            if cat:
                discovered.add(cat)
    except Exception:
        pass

    suggested = canonical_categories()
    merged = sorted(set(discovered) | set(suggested))
    return CategoriesResponse(categories=merged, discovered=sorted(discovered), suggested=suggested)


@router.get("/by-category/{category_slug}", response_model=CategoryBrowseResponse)
async def list_products_by_category(
    category_slug: str,
    req: Request,
    brand: Optional[str] = Query(None, description="Optional brand filter"),
    query: Optional[str] = Query(None, description="Optional user free-text query"),
    gender: Optional[str] = Query(None, description="Optional gender filter: male|female|unisex"),
    limit: int = Query(36, ge=1, le=80),
    use_live_web: bool = Query(True, description="Enable live web retrieval for sparse results"),
):
    """
    Category-first browse endpoint for dashboard/category UX.
    If catalog results are sparse (or user asks for a specific brand), optionally
    performs live retrieval + normalization/embedding and caches candidates.
    """
    supabase = req.state.supabase
    category = category_slug.replace("-", " ").strip().lower()
    intent = CategoryIntentClassifier(supabase=supabase)
    canonical_requested, intent_source, intent_conf = intent.classify(category, query=query)
    logger.info(
        "category_intent requested=%s canonical=%s source=%s confidence=%.2f",
        category,
        canonical_requested,
        intent_source,
        intent_conf,
    )
    category_terms = _expand_terms(category, query)

    # NOTE: `source_url` is intentionally excluded from bulk category fetch.
    # Some rows can contain malformed/oversized payloads that trigger
    # PostgREST JSON generation errors on Supabase edge. Product detail and
    # track-click endpoints still resolve outgoing URLs safely.
    # Avoid complex PostgREST filters here: some projects hit intermittent
    # Supabase edge worker 1101 on ilike/or combinations. Fetch a stable slice
    # and filter in Python for deterministic behavior.
    db_rows_all: list[dict[str, Any]] = []
    try:
        resp = (
            supabase.table("products")
            .select("id, name, brand, category, category_override, gender, gender_override, price, currency, primary_image_url, merged_ids")
            .order("brand")
            .limit(max(200, limit * 8))
            .execute()
        )
        db_rows_all = resp.data or []
    except Exception as e:
        logger.warning(f"primary category fetch failed, retrying safe query: {e}")
        try:
            fallback = (
                supabase.table("products")
                .select("id, name, brand, category, category_override, gender, gender_override, price, currency, primary_image_url, merged_ids")
                .limit(max(250, limit * 10))
                .execute()
            )
            db_rows_all = fallback.data or []
        except Exception as ee:
            logger.warning(f"fallback category fetch failed: {ee}")
            db_rows_all = []

    brand_q = (brand or "").strip().lower()
    text_q = (query or "").strip().lower()
    gender_q = (gender or _user_gender_from_request(req) or "").strip().lower() or None
    db_rows: list[dict[str, Any]] = []
    for row in db_rows_all:
        row_category = (_effective_row_category(row) or "").strip().lower()
        row_brand = (row.get("brand") or "").strip().lower()
        row_name = (row.get("name") or "").strip().lower()
        row_gender = (_effective_row_gender(row) or "").strip().lower()
        row_canonical = infer_canonical_category(name=row_name, raw_category=row_category)

        if category:
            if is_family_category(canonical_requested):
                if row_canonical not in family_children(canonical_requested):
                    continue
            else:
                # For leaf categories, keep strict classification and only allow
                # strong lexical fallback for uncategorized rows.
                if row_canonical != canonical_requested:
                    if not (
                        row_canonical == "apparel"
                        and _strong_uncategorized_match(canonical_requested, row_category, row_name, query)
                        and _category_match(canonical_requested, row_category, row_name, query)
                    ):
                        continue
            if category_exclusion(canonical_requested, row_category, row_name):
                continue
        if brand_q and brand_q not in row_brand:
            continue
        if text_q and text_q not in row_name and text_q not in row_brand:
            continue
        if not _gender_match(row_gender, gender_q):
            continue
        db_rows.append(row)

    db_rows = db_rows[:limit]

    items: list[dict[str, Any]] = []
    for r in db_rows:
        source_url = None
        items.append(ProductSummary(
            product_id=str(r["id"]),
            name=_as_optional_str(r.get("name")) or "Product",
            brand=_as_optional_str(r.get("brand")) or "Unknown",
            category=_effective_row_category(r),
            gender=_effective_row_gender(r),
            price=_as_optional_float(r.get("price")),
            currency=_as_optional_str(r.get("currency")) or "USD",
            primary_image_url=_as_optional_str(r.get("primary_image_url")),
            source_url=source_url,
            source_count=len(r.get("merged_ids") or []),
            source_type="catalog",
            buy_url=source_url,
        ).model_dump())

    should_live_fetch = LIVE_WEB_RETRIEVAL_ENABLED and use_live_web and (len(items) < limit or bool(brand))
    if should_live_fetch:
        try:
            from worker.live_catalog_retriever import LiveCatalogRetriever
            embedder = getattr(req.app.state, "embedder", None)
            retriever = LiveCatalogRetriever(supabase, embedder=embedder)
            live_query = " ".join([
                gender_q or "",
                query or "",
                brand or "",
                category,
                " ".join(sorted(list(category_terms))[:6]),
                "clothing buy",
            ]).strip()
            needed = max(0, limit - len(items))
            if needed > 0:
                live_rows = retriever.fetch_candidates(
                    query_text=live_query,
                    target_category=canonical_requested,
                    max_price=None,
                    brand_hint=brand,
                    gender_hint=gender_q,
                    limit=needed,
                )
                strict_brand_rows: list[dict[str, Any]] = []
                soft_brand_rows: list[dict[str, Any]] = []
                for row in live_rows:
                    row_category = (row.get("category") or "").lower()
                    row_name = (row.get("name") or "").lower()
                    row_canonical = infer_canonical_category(name=row_name, raw_category=row_category)
                    live_gender = _as_optional_str(row.get("gender"))
                    if gender_q and not _gender_match((live_gender or ""), gender_q):
                        continue
                    if category:
                        if is_family_category(canonical_requested):
                            if row_canonical not in family_children(canonical_requested):
                                continue
                        else:
                            if row_canonical != canonical_requested:
                                if not (
                                    row_canonical == "apparel"
                                    and _strong_uncategorized_match(canonical_requested, row_category, row_name, query)
                                    and _category_match(canonical_requested, row_category, row_name, query)
                                ):
                                    continue
                        if category_exclusion(canonical_requested, row_category, row_name):
                            continue
                    buy_url = _as_optional_str(row.get("buy_url"))
                    normalized = ProductSummary(
                        product_id=str(row.get("product_id") or row.get("source_id") or ""),
                        name=_as_optional_str(row.get("name")) or "Product",
                        brand=_as_optional_str(row.get("brand")) or "Web",
                        category=row_canonical,
                        gender=live_gender,
                        price=_as_optional_float(row.get("price")),
                        currency="USD",
                        primary_image_url=_as_optional_str(row.get("image_url")),
                        source_url=buy_url,
                        source_count=None,
                        source_type=row.get("source_type") or "live_web",
                        buy_url=buy_url,
                        data_embedding=row.get("data_embedding"),
                        image_embedding=row.get("image_embedding"),
                    ).model_dump()
                    if brand:
                        if brand.lower() in ((row.get("brand") or "").lower()):
                            strict_brand_rows.append(normalized)
                        else:
                            soft_brand_rows.append(normalized)
                    else:
                        items.append(normalized)

                if brand:
                    selected = strict_brand_rows if strict_brand_rows else soft_brand_rows
                    if not strict_brand_rows and selected:
                        logger.info(
                            "live_fetch brand=%s had no strict matches; using %d closest alternatives",
                            brand,
                            len(selected),
                        )
                    items.extend(selected)
        except Exception as e:
            logger.warning(f"live category retrieval skipped: {e}")

    # Deduplicate by normalized (brand + name) while preserving order.
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        key = f"{(item.get('brand') or '').strip().lower()}|{(item.get('name') or '').strip().lower()}"
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= limit:
            break

    return CategoryBrowseResponse(
        category=canonical_requested,
        brand=brand,
        query=query,
        total=len(deduped),
        items=[ProductSummary(**i) for i in deduped],
    )


@router.post("/{product_id}/track-click", response_model=TrackClickResponse)
async def track_affiliate_click(product_id: str, req: Request):
    """
    Record that a user clicked 'Buy' on a product.
    Returns the affiliate-tagged URL to send the user to.

    Commission model:
      - For brands with affiliate programs: append ?ref=aistylist (or use
        their official affiliate tracking param) so the purchase is attributed
        to us via CJ Affiliate / ShareASale / Rakuten when integrated.
      - For now: we log the click and return the source_url with our ref param.
    """
    supabase = req.state.supabase

    # 1. Fetch the product's source URL
    resp = supabase.table("products") \
        .select("id, name, brand, source_url") \
        .eq("id", product_id) \
        .limit(1) \
        .execute()

    if not resp.data:
        raise HTTPException(404, "Product not found")

    product = resp.data[0]
    source_url = product.get("source_url")

    if not source_url:
        raise HTTPException(422, "No buy link available for this product")

    # 2. Build affiliate-tagged URL
    sep = "&" if "?" in source_url else "?"
    buy_url = f"{source_url}{sep}ref=aistylist&utm_source=aistylist&utm_medium=app"
    affiliate_tagged = True

    # 3. Record the click (best-effort — don't fail buy flow if logging fails)
    user_id = None
    try:
        user = getattr(req.state, "user", None)
        user_id = user["id"] if user else None
    except Exception:
        pass

    try:
        supabase.table("affiliate_clicks").insert({
            "product_id": product_id,
            "user_id": user_id,
            "brand": product.get("brand"),
            "source_url": source_url,
            "buy_url": buy_url,
            "clicked_at": datetime.now(timezone.utc).isoformat(),
        }).execute()
        result = supabase.table("affiliate_clicks") \
            .select("id").eq("product_id", product_id) \
            .order("clicked_at", desc=True).limit(1).execute()
        click_id = result.data[0]["id"] if result.data else "unknown"
    except Exception as e:
        logger.warning(f"Click tracking failed (non-fatal): {e}")
        click_id = "untracked"

    logger.info(
        "affiliate_click product=%s user=%s brand=%s request_id=%s",
        product_id[:8],
        str(user_id)[:8],
        product.get("brand"),
        getattr(req.state, "request_id", None),
    )

    return TrackClickResponse(
        click_id=click_id,
        buy_url=buy_url,
        affiliate_tagged=affiliate_tagged,
    )
