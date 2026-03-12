"""Experience / product-layer APIs for closet-first UX across web and mobile."""

from __future__ import annotations

import csv
import io
import logging
from api.cache import init_redis, cache
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form
from pydantic import BaseModel, Field

from worker.category_taxonomy import canonical_categories
from worker.gender_inference import infer_gender
from worker.recommendation_intent import RecommendationIntentParser
from api.routers._recommendation_observability import (
    create_recommendation_run,
    insert_recommendation_candidates,
    update_recommendation_run,
)
from api.routers._product_display_enrichment import enrich_product_cards
from api.routers._recommendation_presentation import (
    decorate_recommendation_cards,
    build_outfit_groups,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/experience", tags=["experience"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_user_id(req: Request) -> str:
    user = getattr(req.state, "user", None)
    if not user or not user.get("id"):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user["id"]


def _get_user_gender(req: Request) -> Optional[str]:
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


def _is_internal_admin(req: Request) -> bool:
    user = getattr(req.state, "user", None) or {}
    email = str(user.get("email") or "").strip().lower() if isinstance(user, dict) else ""
    metadata = user.get("user_metadata") if isinstance(user, dict) else None
    app_metadata = user.get("app_metadata") if isinstance(user, dict) else None
    if isinstance(metadata, dict) and bool(metadata.get("is_admin")):
        return True
    if isinstance(app_metadata, dict) and str(app_metadata.get("role") or "").lower() in {"admin", "internal_admin"}:
        return True
    allowlist = [x.strip().lower() for x in (os.getenv("INTERNAL_ADMIN_EMAILS") or "").split(",") if x.strip()]
    if email and email in allowlist:
        return True
    # Explicit local dev override only (disabled by default).
    return os.getenv("INTERNAL_ADMIN_DEV_OVERRIDE", "false").lower() == "true"


def _require_internal_admin(req: Request) -> None:
    _get_user_id(req)
    if not _is_internal_admin(req):
        raise HTTPException(status_code=403, detail="Internal admin mode required.")


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_table_select(supabase, table: str, select: str, *, user_id: Optional[str] = None):
    try:
        q = supabase.table(table).select(select)
        if user_id:
            q = q.eq("user_id", user_id)
        return q.execute().data or []
    except Exception as e:
        logger.info("safe_table_select skipped table=%s: %s", table, e)
        return []


def _safe_upsert(supabase, table: str, payload: dict[str, Any], *, on_conflict: Optional[str] = None):
    try:
        q = supabase.table(table).upsert(payload, on_conflict=on_conflict) if on_conflict else supabase.table(table).upsert(payload)
        return q.execute()
    except Exception as e:
        logger.info("safe_upsert skipped table=%s: %s", table, e)
        return None


def _safe_insert(supabase, table: str, payload: dict[str, Any]):
    try:
        return supabase.table(table).insert(payload).execute()
    except Exception as e:
        logger.info("safe_insert skipped table=%s: %s", table, e)
        return None


def _safe_single(supabase, table: str, select: str, **filters):
    try:
        q = supabase.table(table).select(select)
        for k, v in filters.items():
            q = q.eq(k, v)
        return q.limit(1).execute().data[0]
    except Exception:
        return None


def _category_family(category: Optional[str]) -> str:
    c = (category or "").strip().lower()
    if c in {"pants", "jeans", "shorts", "skirts", "leggings", "bottoms"}:
        return "bottoms"
    if c in {"tshirts", "shirts", "polos", "sweaters", "hoodies", "tops", "vests"}:
        return "tops"
    if c in {"jackets", "coats", "blazers", "outerwear"}:
        return "outerwear"
    if c in {"shoes", "footwear"}:
        return "footwear"
    if c in {"bags", "hats", "belts", "accessories", "socks"}:
        return "accessories"
    if c in {"dresses", "jumpsuits", "onepieces"}:
        return "onepieces"
    return c or "uncategorized"


def _wardrobe_gap_cards(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    analyzed = [i for i in items if (i.get("status") in {"analyzed", "completed"}) and not i.get("deleted_at")]
    for i in analyzed:
        fam = _category_family(i.get("category"))
        counts[fam] = counts.get(fam, 0) + 1

    tops = counts.get("tops", 0)
    bottoms = counts.get("bottoms", 0)
    footwear = counts.get("footwear", 0)
    outerwear = counts.get("outerwear", 0)
    accessories = counts.get("accessories", 0)

    cards: list[dict[str, Any]] = []
    if bottoms > tops:
        cards.append({
            "type": "wardrobe_gap",
            "title": "Add tops to reuse your bottoms",
            "description": f"You have {bottoms} bottom pieces and {tops} tops. A few shirts can unlock more outfits.",
            "target_category": "tops",
            "priority": 0.95,
        })
    if tops > bottoms:
        cards.append({
            "type": "wardrobe_gap",
            "title": "Add bottoms to complete more looks",
            "description": f"You have {tops} tops and {bottoms} bottoms. Pants/jeans will improve outfit rotation.",
            "target_category": "bottoms",
            "priority": 0.9,
        })
    if footwear == 0 and (tops + bottoms) >= 2:
        cards.append({
            "type": "wardrobe_gap",
            "title": "Footwear missing from outfit planning",
            "description": "Add one shoe profile to improve complete outfit suggestions.",
            "target_category": "footwear",
            "priority": 0.72,
        })
    if outerwear == 0 and (tops + bottoms) >= 3:
        cards.append({
            "type": "wardrobe_gap",
            "title": "Outerwear layer opportunity",
            "description": "A jacket or coat can turn repeated base outfits into new looks.",
            "target_category": "outerwear",
            "priority": 0.66,
        })
    if accessories == 0 and (tops + bottoms) >= 3:
        cards.append({
            "type": "wardrobe_gap",
            "title": "Accessories can multiply looks",
            "description": "Belts, bags, or hats can create variation without replacing core garments.",
            "target_category": "accessories",
            "priority": 0.58,
        })

    if not cards:
        cards.append({
            "type": "wardrobe_health",
            "title": "Balanced wardrobe base",
            "description": "Your current wardrobe mix is balanced enough to generate matching recommendations.",
            "target_category": None,
            "priority": 0.5,
        })

    return sorted(cards, key=lambda x: float(x.get("priority", 0)), reverse=True)[:4]


def _fit_profile_summary(measurements_row: Optional[dict[str, Any]], fit_profile_row: Optional[dict[str, Any]]) -> dict[str, Any]:
    m = measurements_row or {}
    p = fit_profile_row or {}
    fields = ["height", "weight", "waist", "chest", "hips", "inseam", "shoulder_width"]
    filled = sum(1 for f in fields if m.get(f) is not None)
    completeness = round(filled / len(fields), 2)
    ideal_fit = p.get("ideal_fit") or {
        "tops": p.get("preferred_fit_tops") or "regular",
        "bottoms": p.get("preferred_fit_bottoms") or "regular",
        "outerwear": p.get("preferred_fit_outerwear") or "regular",
    }
    return {
        "measurements": {k: m.get(k) for k in fields},
        "ideal_fit": ideal_fit,
        "fit_goals": p.get("fit_goals") or [],
        "occasion_focus": p.get("occasion_focus") or [],
        "avatar_profile": p.get("avatar_profile") or None,
        "completeness": completeness,
        "is_ready_for_fit": completeness >= 0.5,
    }


def _dim_score(value: Any) -> float:
    if isinstance(value, dict):
        try:
            return float(value.get("score") or 0.0)
        except Exception:
            return 0.0
    try:
        return float(value or 0.0)
    except Exception:
        return 0.0


def _normalize_product_summary(row: dict[str, Any]) -> dict[str, Any]:
    effective_gender = row.get("gender_override") or row.get("gender")
    effective_category = row.get("category_override") or row.get("category")
    return {
        "product_id": row.get("id") or row.get("product_id"),
        "name": row.get("name"),
        "brand": row.get("brand"),
        "category": effective_category,
        "gender": effective_gender,
        "price": row.get("price"),
        "currency": row.get("currency") or "USD",
        "primary_image_url": row.get("primary_image_url") or row.get("image_url"),
        "source_url": row.get("source_url"),
        "buy_url": row.get("buy_url"),
        "source_type": row.get("source_type") or "catalog",
        "style_tags": row.get("style_tags") or [],
        "occasion_tags": row.get("occasion_tags") or [],
    }


def _gender_matches_user(row_gender: Optional[str], user_gender: Optional[str]) -> bool:
    if not user_gender:
        return True
    rg = (row_gender or "").strip().lower()
    ug = (user_gender or "").strip().lower()
    if not rg:
        return False
    if ug == "male":
        return rg in {"male", "men", "man", "unisex"}
    if ug == "female":
        return rg in {"female", "women", "woman", "unisex"}
    if ug == "unisex":
        return rg == "unisex"
    return True


def _effective_product_gender(row: dict[str, Any]) -> Optional[str]:
    stored = str(row.get("gender_override") or row.get("gender") or "").strip().lower()
    inferred = infer_gender(
        raw_data={"category": str(row.get("category") or "")},
        normalized_title=str(row.get("name") or ""),
        canonical_url=str(row.get("source_url") or ""),
        source=str(row.get("brand") or ""),
    ).strip().lower()
    if inferred == "men":
        return "male"
    if inferred == "women":
        return "female"
    if inferred == "unisex":
        return stored or "unisex"
    return stored or None


def _effective_product_category(row: dict[str, Any]) -> Optional[str]:
    return str(row.get("category_override") or row.get("category") or "").strip().lower() or None


def _fetch_trending_products(supabase, *, limit: int = 12, user_gender: Optional[str] = None) -> list[dict[str, Any]]:
    rows = []
    try:
        # Prefer products enriched with style attributes for richer UI cards.
        style_rows = (
            supabase.table("product_style_attributes")
            .select("product_id,style_tags,occasion_tags,confidence")
            .order("confidence", desc=True)
            .limit(limit * 3)
            .execute()
            .data
            or []
        )
        ids = [r.get("product_id") for r in style_rows if r.get("product_id")]
        ids = [x for x in ids if x]
        if ids:
            prod_rows = (
                supabase.table("products")
                .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
                .in_("id", ids[: limit * 3])
                .execute()
                .data
                or []
            )
            pmap = {r.get("id"): r for r in prod_rows}
            for s in style_rows:
                pid = s.get("product_id")
                if pid in pmap:
                    r = dict(pmap[pid])
                    if not _gender_matches_user(_effective_product_gender(r), user_gender):
                        continue
                    r["style_tags"] = s.get("style_tags") or []
                    r["occasion_tags"] = s.get("occasion_tags") or []
                    rows.append(r)
                    if len(rows) >= limit:
                        break
    except Exception:
        rows = []

    if rows:
        return [_normalize_product_summary(r) for r in rows[:limit]]

    try:
        prod_rows = (
            supabase.table("products")
            .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
            .order("brand")
            .limit(limit * 3)
            .execute()
            .data
            or []
        )
        filtered = [r for r in prod_rows if _gender_matches_user(_effective_product_gender(r), user_gender)]
        return [_normalize_product_summary(r) for r in filtered[:limit]]
    except Exception:
        return []


def _recent_view_product_ids(supabase, user_id: str, limit: int = 12) -> list[str]:
    rows = _safe_table_select(
        supabase,
        "user_recent_views",
        "product_id,viewed_at",
        user_id=user_id,
    )
    rows = [r for r in rows if r.get("product_id")]
    rows.sort(key=lambda r: r.get("viewed_at") or "", reverse=True)
    return [str(r["product_id"]) for r in rows[:limit]]


def _fetch_products_by_ids(supabase, ids: list[str], *, user_gender: Optional[str] = None) -> list[dict[str, Any]]:
    if not ids:
        return []
    try:
        rows = (
            supabase.table("products")
            .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
            .in_("id", ids)
            .execute()
            .data
            or []
        )
        pos = {pid: i for i, pid in enumerate(ids)}
        rows.sort(key=lambda r: pos.get(str(r.get("id")), 999999))
        if user_gender:
            rows = [r for r in rows if _gender_matches_user(_effective_product_gender(r), user_gender)]
        # enrich style attrs best-effort
        try:
            srows = (
                supabase.table("product_style_attributes")
                .select("product_id,style_tags,occasion_tags")
                .in_("product_id", ids)
                .execute()
                .data
                or []
            )
            smap = {str(r["product_id"]): r for r in srows if r.get("product_id")}
        except Exception:
            smap = {}
        out = []
        for r in rows:
            rr = dict(r)
            sr = smap.get(str(r.get("id"))) or {}
            rr["style_tags"] = sr.get("style_tags") or []
            rr["occasion_tags"] = sr.get("occasion_tags") or []
            out.append(_normalize_product_summary(rr))
        return out
    except Exception:
        return []


def _fetch_products_by_category(
    supabase,
    category: str,
    *,
    limit: int = 12,
    user_gender: Optional[str] = None,
    max_price: Optional[float] = None,
) -> list[dict[str, Any]]:
    cat = (category or "").strip().lower()
    if not cat:
        return []
    try:
        q = (
            supabase.table("products")
            .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
            .order("updated_at", desc=True)
            .limit(max(1, min(limit, 50)))
        )
        q = q.or_(f"category.eq.{cat},category_override.eq.{cat}")
        if max_price is not None:
            q = q.lte("price", max_price)
        rows = q.execute().data or []
        out = [_normalize_product_summary(r) for r in rows]
        if user_gender:
            out = [r for r in out if _gender_matches_user(_effective_product_gender(r), user_gender)]
        return out[:limit]
    except Exception:
        return []


def _derive_size_recommendation(measurements: dict[str, Any], item_category: Optional[str], fit_profile: dict[str, Any]) -> dict[str, Any]:
    cat = _category_family(item_category)
    waist = measurements.get("waist")
    chest = measurements.get("chest")
    hips = measurements.get("hips")
    inseam = measurements.get("inseam")
    shoulder = measurements.get("shoulder_width")
    preferred = (fit_profile.get("ideal_fit") or {}).get(cat) or "regular"

    # Category-specific anchor selection and confidence (still heuristic, but not static).
    if cat in {"tops", "outerwear"}:
        primary_anchor = chest
        secondary_anchor = shoulder
        fields_used = [v for v in [chest, shoulder] if v is not None]
        thresholds = [86, 94, 104, 114, 124]
        anchor_name = "chest"
    elif cat == "bottoms":
        primary_anchor = waist
        secondary_anchor = hips
        tertiary_anchor = inseam
        fields_used = [v for v in [waist, hips, inseam] if v is not None]
        thresholds = [76, 84, 94, 104, 114]
        anchor_name = "waist"
    else:
        primary_anchor = chest or waist or hips
        secondary_anchor = None
        fields_used = [v for v in [chest, waist, hips] if v is not None]
        thresholds = [84, 92, 102, 112, 122]
        anchor_name = "body"

    anchor = primary_anchor if primary_anchor is not None else secondary_anchor
    if cat == "bottoms" and anchor is None:
        anchor = hips
    if anchor is None:
        size = "M"
        conf = 0.38
        confidence_reasons = [
            {"label": "Limited measurements", "detail": "Add waist/chest/hips to improve size guidance."},
        ]
    else:
        a = float(anchor)
        if a < thresholds[0]:
            size = "XS"
        elif a < thresholds[1]:
            size = "S"
        elif a < thresholds[2]:
            size = "M"
        elif a < thresholds[3]:
            size = "L"
        elif a < thresholds[4]:
            size = "XL"
        else:
            size = "XXL"
            
        # Calculate dynamic confidence based on available profile data
        required_fields = 3 if cat == "bottoms" else 2
        measurement_coverage = min(len(fields_used) / required_fields, 1.0)
        
        # Base confidence is lower so missing data actually shows up as low confidence
        base_conf = 0.30 
        coverage_boost = 0.50 * measurement_coverage 
        profile_bonus = 0.06 if preferred in {"regular", "relaxed", "slim"} else 0.0
        
        # Natural salt to prevent identical flat percentages across items
        salt_variance = ((len(cat) + len(size)) % 8) / 100.0
        
        conf = base_conf + coverage_boost + profile_bonus + salt_variance
        
        # Cap confidence unless fully measured
        if measurement_coverage < 1.0:
            conf = min(conf, 0.72)
            if len(fields_used) == 1:
                conf = min(conf, 0.55) # Cap at 55% if only one measurement is present
                
        confidence_reasons = [
            {"label": "Measurements used", "detail": f"Based on your {anchor_name} measurement and fit preference."},
            {"label": "Profile completeness", "detail": f"{len(fields_used)}/{required_fields} relevant body measurements available."},
        ]

    if preferred == "relaxed" and size not in {"XL", "XXL"}:
        size = {"XS":"S","S":"M","M":"L","L":"XL"}.get(size, size)
    if preferred == "slim" and size not in {"XS", "S"}:
        size = {"XXL":"XL","XL":"L","L":"M","M":"S"}.get(size, size)

    conf = round(max(0.15, min(conf, 0.96)), 2)
    confidence_label = "High" if conf >= 0.8 else ("Medium" if conf >= 0.55 else "Low")
    fit_text = {
        "relaxed": "Roomier fit based on your preference",
        "slim": "Closer fit based on your preference",
        "regular": "Balanced fit based on your preference",
    }.get(preferred, "Fit based on your profile")
    return {
        "recommended_size": size,
        "confidence": conf,
        "confidence_label": confidence_label,
        "confidence_reasons": confidence_reasons,
        "fit_preference": preferred,
        "fit_text": fit_text,
        "sizing_confidence_source": "Estimated from your profile measurements",
    }


def _display_match_score(rerank_score: float | None, visual_similarity: float | None, *, style_match_score: float | None = None, compatibility_mode: bool) -> float:
    # User-facing score should not expose negative raw similarity. Convert to a bounded 0..1 score.
    rr = float(rerank_score or 0.0)
    vs = float(visual_similarity or 0.0)
    if compatibility_mode:
        if style_match_score is not None:
            return round(max(0.08, min(1.0, float(style_match_score))), 4)
        # Center around modest scores and compress extremes.
        base = max(0.0, rr)
        score = min(1.0, (base * 1.8))
        # Guarantee a minimum visible score for kept results, but avoid inflating weak matches.
        return round(max(0.08, score), 4) if base > 0 else 0.0
    # Similar-item mode: use clamped visual similarity.
    return round(max(0.0, min(1.0, vs)), 4)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ExperienceHomeResponse(BaseModel):
    wardrobe_stats: dict[str, Any]
    fit_profile: dict[str, Any]
    gap_cards: list[dict[str, Any]]
    categories: list[str]
    recommendations: list[dict[str, Any]]
    trending: list[dict[str, Any]]
    recent_wardrobe: list[dict[str, Any]]
    recent_views: list[dict[str, Any]]


class FitProfileUpdateRequest(BaseModel):
    height: Optional[float] = None
    weight: Optional[float] = None
    chest: Optional[float] = None
    waist: Optional[float] = None
    hips: Optional[float] = None
    inseam: Optional[float] = None
    shoulder_width: Optional[float] = None
    preferred_fit_tops: Optional[str] = "regular"
    preferred_fit_bottoms: Optional[str] = "regular"
    preferred_fit_outerwear: Optional[str] = "regular"
    fit_goals: list[str] = Field(default_factory=list)
    occasion_focus: list[str] = Field(default_factory=list)


class AvatarProfileRequest(BaseModel):
    body_shape: Optional[str] = None
    skin_tone: Optional[str] = None
    hair_style: Optional[str] = None
    pose: Optional[str] = None
    notes: Optional[str] = None
    dimensions_override: Optional[dict[str, float]] = None


class OutfitBuilderRequest(BaseModel):
    base_item_id: str
    target_category: Optional[str] = None
    occasion: Optional[str] = None
    color: Optional[str] = None
    max_price: Optional[float] = None
    recommendation_goal_prompt: Optional[str] = None
    upload_type_hint: Optional[str] = None
    use_live_web: bool = True
    limit: int = 8


class FitFeedbackRequest(BaseModel):
    product_id: str
    recommended_size: str
    actual_fit: str
    product_measurements_snapshot: Optional[dict[str, Any]] = None


class ProductViewRequest(BaseModel):
    product_id: str


class SavedProductToggleRequest(BaseModel):
    product_id: str
    list_type: str = "bookmark"  # bookmark | compare


class SavedCompareSyncRequest(BaseModel):
    product_ids: list[str] = Field(default_factory=list)


class AffiliateManualImportItem(BaseModel):
    retailer: str
    network: str
    sku: str
    name: str
    category: Optional[str] = None
    gender: Optional[str] = None
    price: Optional[float] = None
    currency: str = "USD"
    image_url: Optional[str] = None
    product_url: Optional[str] = None
    description: Optional[str] = None
    commission_rate: Optional[float] = None
    source_payload: Optional[dict[str, Any]] = None


class AffiliateManualImportRequest(BaseModel):
    items: list[AffiliateManualImportItem]
    source_label: str = "manual_seed"


class AffiliateNetworkAccountUpdateRequest(BaseModel):
    applied: Optional[bool] = None
    approved: Optional[bool] = None
    status: Optional[str] = None
    notes: Optional[str] = None
    retailer_count: Optional[int] = None


class AffiliateRunImportRequest(BaseModel):
    source_url: Optional[str] = None
    retailer: Optional[str] = None
    dry_run: bool = False
    max_items: int = 500


# ---------------------------------------------------------------------------
# Experience endpoints
# ---------------------------------------------------------------------------

@router.get("/home", response_model=ExperienceHomeResponse)
async def get_home(req: Request, limit: int = 8):
    supabase = req.state.supabase
    user_id = _get_user_id(req)

    wardrobe = _safe_table_select(supabase, "user_wardrobe", "id,image_url,mask_url,category,color,status,created_at,deleted_at", user_id=user_id)
    wardrobe = [w for w in wardrobe if not w.get("deleted_at")]
    wardrobe.sort(key=lambda x: x.get("created_at") or "", reverse=True)

    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    measurements = measurements_rows[0] if measurements_rows else None

    fit_profile = _safe_single(supabase, "user_fit_profiles", "*", user_id=user_id) or {}
    fit_summary = _fit_profile_summary(measurements, fit_profile)

    user_gender = _get_user_gender(req)
    recommendations: list[dict[str, Any]] = []
    analyzed = [w for w in wardrobe if (w.get("status") in {"analyzed", "completed"})]
    if analyzed:
        try:
            from worker.recommender import Recommender, SimilarityFilters
            rec = Recommender(supabase, user_id=user_id)
            latest = analyzed[0]
            filters = SimilarityFilters(category=None, use_live_web=True, user_gender=user_gender, compatibility_mode=True)
            raw = rec.find_similar(latest["id"], limit=limit, filters=filters)
            recommendations = [
                {
                    "product_id": r.product_id,
                    "name": r.name,
                    "brand": r.brand,
                    "category": r.category,
                    "gender": r.gender,
                    "price": r.price,
                    "currency": "USD",
                    "primary_image_url": r.image_url,
                    "buy_url": r.buy_url,
                    "source_type": r.source_type,
                    "fit_note": r.fit_note,
                    "style_tags": r.style_tags,
                    "occasion_tags": r.occasion_tags,
                    "stylist_explanation": r.stylist_explanation,
                    "match_score": _display_match_score(r.rerank_score, r.similarity_score, style_match_score=r.compatibility.get("style_match_score"), compatibility_mode=True),
                    "visual_similarity_score": max(0.0, min(1.0, float(r.similarity_score or 0.0))),
                    "size_recommendation": _derive_size_recommendation(measurements or {}, r.category, fit_summary),
                    "confidence_dimensions": r.confidence_dimensions or {},
                    "compatibility": r.compatibility or {},
                    "reasons": [rr if isinstance(rr, dict) else rr.to_dict() for rr in r.reasons],
                }
                for r in raw
            ]
            recommendations = enrich_product_cards(supabase, recommendations, user_id=user_id)
            recommendations = decorate_recommendation_cards(recommendations)
        except Exception as e:
            logger.info("home recommendations skipped: %s", e)

    trending = _fetch_trending_products(supabase, limit=max(limit, 10), user_gender=user_gender)
    recent_view_ids = _recent_view_product_ids(supabase, user_id, limit=limit)
    recent_views = _fetch_products_by_ids(supabase, recent_view_ids, user_gender=user_gender)
    if measurements is not None:
        for arr in (trending, recent_views):
            for x in arr:
                x["size_recommendation"] = _derive_size_recommendation(measurements, x.get("category"), fit_summary)
    trending = enrich_product_cards(supabase, trending, user_id=user_id)
    recent_views = enrich_product_cards(supabase, recent_views, user_id=user_id)
    trending = decorate_recommendation_cards(trending)
    recent_views = decorate_recommendation_cards(recent_views)

    return ExperienceHomeResponse(
        wardrobe_stats={
            "total": len(wardrobe),
            "analyzed": len([w for w in wardrobe if w.get("status") in {"analyzed", "completed"}]),
            "categories": sorted({(w.get("category") or "unknown") for w in wardrobe}),
        },
        fit_profile=fit_summary,
        gap_cards=_wardrobe_gap_cards(wardrobe),
        categories=canonical_categories(),
        recommendations=recommendations,
        trending=trending,
        recent_wardrobe=wardrobe[:8],
        recent_views=recent_views,
    )


@router.get("/for-you")
async def get_for_you(req: Request, limit: int = 8):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    user_gender = _get_user_gender(req)
    limit = max(4, min(limit, 24))

    wardrobe = _safe_table_select(
        supabase,
        "user_wardrobe",
        "id,category,image_url,mask_url,status,deleted_at,created_at,recommendation_goal_prompt",
        user_id=user_id,
    )
    wardrobe = [w for w in wardrobe if not w.get("deleted_at")]
    wardrobe.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    analyzed = [w for w in wardrobe if (w.get("status") in {"analyzed", "completed"})]

    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    measurements = measurements_rows[0] if measurements_rows else None
    fit_profile = _safe_single(supabase, "user_fit_profiles", "*", user_id=user_id) or {}
    fit_summary = _fit_profile_summary(measurements, fit_profile)

    wardrobe_reuse: list[dict[str, Any]] = []
    if analyzed:
        try:
            from worker.recommender import Recommender, SimilarityFilters
            rec = Recommender(supabase, user_id=user_id)
            filters = SimilarityFilters(user_gender=user_gender, use_live_web=True, strict_gender=True, compatibility_mode=False)
            raw = rec.find_similar(str(analyzed[0]["id"]), limit=max(limit, 10), filters=filters)
            wardrobe_reuse = [{
                "product_id": r.product_id,
                "source_id": r.source_id,
                "name": r.name,
                "brand": r.brand,
                "category": r.category,
                "gender": r.gender,
                "price": r.price,
                "currency": "USD",
                "primary_image_url": r.image_url,
                "image_url": r.image_url,
                "buy_url": r.buy_url,
                "source_type": r.source_type,
                "fit_note": r.fit_note,
                "style_tags": r.style_tags,
                "occasion_tags": r.occasion_tags,
                "stylist_explanation": r.stylist_explanation,
                "match_score": _display_match_score(r.rerank_score, r.similarity_score, compatibility_mode=False),
                "visual_similarity_score": max(0.0, min(1.0, float(r.similarity_score or 0.0))),
                "size_recommendation": _derive_size_recommendation(measurements or {}, r.category, fit_summary),
                "profile_size_recommendation": _derive_size_recommendation(measurements or {}, r.category, fit_summary),
                "confidence_dimensions": r.confidence_dimensions or {},
                "compatibility": r.compatibility or {},
                "reasons": [rr if isinstance(rr, dict) else rr.to_dict() for rr in r.reasons],
            } for r in raw]
        except Exception as e:
            logger.info("for_you wardrobe_reuse skipped: %s", e)
            wardrobe_reuse = []

    gap_cards = _wardrobe_gap_cards(wardrobe)
    gap_items: list[dict[str, Any]] = []
    for gap in gap_cards:
        tgt = gap.get("target_category")
        if not tgt:
            continue
        cat_rows = _fetch_products_by_category(supabase, tgt, limit=6, user_gender=user_gender)
        if not cat_rows:
            continue
        for row in cat_rows:
            if measurements:
                row["size_recommendation"] = _derive_size_recommendation(measurements, row.get("category"), fit_summary)
                row["profile_size_recommendation"] = row["size_recommendation"]
            row["for_you_context"] = {"gap_card": gap}
        gap_items.extend(cat_rows)
        if len(gap_items) >= limit:
            break

    trending = _fetch_trending_products(supabase, limit=max(limit, 12), user_gender=user_gender)
    recent_views = _fetch_products_by_ids(supabase, _recent_view_product_ids(supabase, user_id, limit=max(limit, 12)), user_gender=user_gender)
    if measurements:
        for arr in (trending, recent_views):
            for x in arr:
                x["size_recommendation"] = _derive_size_recommendation(measurements, x.get("category"), fit_summary)
                x["profile_size_recommendation"] = x["size_recommendation"]

    # Bookmarks drive price-drop and restock modules.
    bookmark_rows = []
    try:
        bookmark_rows = (
            supabase.table("user_product_lists")
            .select("product_id")
            .eq("user_id", user_id)
            .eq("list_type", "bookmark")
            .order("updated_at", desc=True)
            .limit(30)
            .execute()
            .data
            or []
        )
    except Exception:
        bookmark_rows = []
    bookmark_ids = [str(r.get("product_id")) for r in bookmark_rows if r.get("product_id")]
    bookmarks = _fetch_products_by_ids(supabase, bookmark_ids, user_gender=user_gender) if bookmark_ids else []
    if measurements:
        for x in bookmarks:
            x["size_recommendation"] = _derive_size_recommendation(measurements, x.get("category"), fit_summary)
            x["profile_size_recommendation"] = x["size_recommendation"]

    for arr_name, arr in {
        "wardrobe_reuse": wardrobe_reuse,
        "gap_items": gap_items,
        "trending": trending,
        "recent_views": recent_views,
        "bookmarks": bookmarks,
    }.items():
        enriched = enrich_product_cards(supabase, arr, user_id=user_id)
        enriched = decorate_recommendation_cards(enriched)
        if arr_name == "wardrobe_reuse":
            wardrobe_reuse = enriched
        elif arr_name == "gap_items":
            gap_items = enriched
        elif arr_name == "trending":
            trending = enriched
        elif arr_name == "recent_views":
            recent_views = enriched
        elif arr_name == "bookmarks":
            bookmarks = enriched

    confidence_safe = [
        x for x in wardrobe_reuse
        if (_dim_score((x.get("confidence_dimensions") or {}).get("fit")) >= 0.7)
        and (_dim_score((x.get("confidence_dimensions") or {}).get("catalog")) >= 0.6)
    ][:limit]

    price_drop_watch = [x for x in bookmarks if (x.get("price_change_summary") or {}).get("direction") == "down"][:limit]
    restock_alerts = [x for x in bookmarks if (x.get("availability_summary") or {}).get("in_stock") is True][:limit]

    modules: list[dict[str, Any]] = []
    if wardrobe_reuse:
        modules.append({
            "key": "wear_what_you_own_better",
            "title": "Wear what you own better",
            "description": "Outfit ideas seeded from your latest wardrobe item and reranked for compatibility.",
            "items": wardrobe_reuse[:limit],
        })
    if gap_items:
        modules.append({
            "key": "wardrobe_gap_recommendations",
            "title": "Wardrobe gap recommendations",
            "description": "Pieces that unlock more combinations with what you already own.",
            "items": gap_items[:limit],
            "metadata": {"gap_cards": gap_cards},
        })
    if price_drop_watch:
        modules.append({
            "key": "price_drop_watchlist",
            "title": "Price-drop watchlist",
            "description": "Saved items with a recent price drop.",
            "items": price_drop_watch,
        })
    if restock_alerts:
        modules.append({
            "key": "restock_fresh_stock_alerts",
            "title": "Restock / fresh stock alerts",
            "description": "Saved items currently in stock with recent availability signals.",
            "items": restock_alerts,
        })
    if confidence_safe:
        modules.append({
            "key": "confidence_safe_picks",
            "title": "Confidence-safe picks",
            "description": "Items with stronger fit, catalog, and review signals.",
            "items": confidence_safe,
        })
    if recent_views:
        modules.append({
            "key": "continue_exploring",
            "title": "Continue exploring",
            "description": "Similar items near what you recently viewed.",
            "items": recent_views[:limit],
        })
    if trending:
        modules.append({
            "key": "explore_mode",
            "title": "Explore mode",
            "description": "Trending and seasonal picks filtered to your profile audience.",
            "items": trending[:limit],
        })

    # Last-resort fallback so the page is never empty while data coverage is improving.
    if not modules:
        fallback = _fetch_trending_products(supabase, limit=max(limit, 8), user_gender=None)
        if measurements:
            for x in fallback:
                x["size_recommendation"] = _derive_size_recommendation(measurements, x.get("category"), fit_summary)
                x["profile_size_recommendation"] = x["size_recommendation"]
        fallback = enrich_product_cards(supabase, fallback, user_id=user_id)
        fallback = decorate_recommendation_cards(fallback)
        if fallback:
            modules.append({
                "key": "explore_mode_fallback",
                "title": "Explore mode",
                "description": "Fallback discovery feed while your personalized catalog signals are building.",
                "items": fallback[:limit],
            })

    return {
        "modules": modules,
        "recent_wardrobe": [
            {
                "id": w.get("id"),
                "category": w.get("category"),
                "image_url": w.get("mask_url") or w.get("image_url"),
                "status": w.get("status"),
                "created_at": w.get("created_at"),
            }
            for w in wardrobe[:12]
        ],
        "wardrobe_stats": {
            "total": len(wardrobe),
            "analyzed": len(analyzed),
        },
        "fit_profile": fit_summary,
        "generated_at": _utcnow_iso(),
    }


@router.get("/fit-profile")
async def get_fit_profile(req: Request):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    measurements = measurements_rows[0] if measurements_rows else None
    fit_profile = _safe_single(supabase, "user_fit_profiles", "*", user_id=user_id) or {}
    feedback = _safe_table_select(supabase, "user_fit_feedback", "id,recommended_size,actual_fit,created_at", user_id=user_id)
    feedback.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    actual_fit_counts: dict[str, int] = {}
    for row in feedback:
        key = (row.get("actual_fit") or "unknown").strip().lower()
        actual_fit_counts[key] = actual_fit_counts.get(key, 0) + 1
    summary = _fit_profile_summary(measurements, fit_profile)
    summary["feedback_summary"] = {
        "total": len(feedback),
        "distribution": actual_fit_counts,
        "recent": feedback[:8],
    }
    return summary


@router.put("/fit-profile")
async def save_fit_profile(req: Request, body: FitProfileUpdateRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    now = _utcnow_iso()

    # Upsert measurements snapshot to existing table.
    m_payload = {
        "user_id": user_id,
        "height": body.height,
        "weight": body.weight,
        "chest": body.chest,
        "waist": body.waist,
        "hips": body.hips,
        "inseam": body.inseam,
        "shoulder_width": body.shoulder_width,
        "source": "manual_app_input",
        "confidence": 0.95,
    }
    # Try update latest row first.
    existing_m = _safe_single(supabase, "user_measurements", "id", user_id=user_id)
    if existing_m and existing_m.get("id"):
        try:
            supabase.table("user_measurements").update(m_payload).eq("id", existing_m["id"]).eq("user_id", user_id).execute()
        except Exception:
            _safe_insert(supabase, "user_measurements", m_payload)
    else:
        _safe_insert(supabase, "user_measurements", m_payload)

    fp_payload = {
        "user_id": user_id,
        "preferred_fit_tops": body.preferred_fit_tops or "regular",
        "preferred_fit_bottoms": body.preferred_fit_bottoms or "regular",
        "preferred_fit_outerwear": body.preferred_fit_outerwear or "regular",
        "ideal_fit": {
            "tops": body.preferred_fit_tops or "regular",
            "bottoms": body.preferred_fit_bottoms or "regular",
            "outerwear": body.preferred_fit_outerwear or "regular",
        },
        "fit_goals": body.fit_goals or [],
        "occasion_focus": body.occasion_focus or [],
        "updated_at": now,
    }
    saved_profile = None
    try:
        saved_profile = (
            supabase.table("user_fit_profiles")
            .upsert(fp_payload, on_conflict="user_id")
            .execute()
        )
    except Exception as e:
        logger.info("user_fit_profiles unavailable; fit preferences persisted only in response: %s", e)

    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return _fit_profile_summary(measurements_rows[0] if measurements_rows else None, fp_payload)


@router.get("/avatar-profile")
async def get_avatar_profile(req: Request):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    fit_profile = _safe_single(supabase, "user_fit_profiles", "avatar_profile", user_id=user_id) or {}
    avatar = fit_profile.get("avatar_profile") if isinstance(fit_profile, dict) else None
    if avatar:
        return {"avatar_profile": avatar, "source": "saved_profile"}

    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    m = measurements_rows[0] if measurements_rows else {}
    derived = {
        "body_shape": "balanced",
        "pose": "front_relaxed",
        "dimensions": {
            "height": m.get("height"),
            "chest": m.get("chest"),
            "waist": m.get("waist"),
            "hips": m.get("hips"),
            "inseam": m.get("inseam"),
        },
        "render_mode": "2d_placeholder",
    }
    return {"avatar_profile": derived, "source": "derived_from_measurements"}


@router.put("/avatar-profile")
async def save_avatar_profile(req: Request, body: AvatarProfileRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    avatar_profile = {
        "body_shape": body.body_shape,
        "skin_tone": body.skin_tone,
        "hair_style": body.hair_style,
        "pose": body.pose or "front_relaxed",
        "notes": body.notes,
        "dimensions_override": body.dimensions_override or {},
        "updated_at": _utcnow_iso(),
        "render_mode": "2d_placeholder",
    }
    try:
        supabase.table("user_fit_profiles").upsert(
            {"user_id": user_id, "avatar_profile": avatar_profile, "updated_at": _utcnow_iso()},
            on_conflict="user_id",
        ).execute()
    except Exception as e:
        logger.info("avatar_profile save skipped (table missing): %s", e)
    return {"avatar_profile": avatar_profile, "saved": True}


@router.post("/outfit-builder")
async def outfit_builder(req: Request, body: OutfitBuilderRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)

    # ownership check + context
    item = _safe_single(supabase, "user_wardrobe", "*", id=body.base_item_id, user_id=user_id)
    if not item:
        raise HTTPException(status_code=404, detail="Base wardrobe item not found")

    vision_analysis = (item.get("landmarks") or {}).get("visual_profile", {}).get("vision_analysis", {})
    matching_strategy = vision_analysis.get("matching_strategy")
    preferred_target_categories = [
        str(x).strip().lower()
        for x in ((vision_analysis.get("structured_strategy") or {}).get("preferred_target_categories") or [])
        if str(x).strip()
    ]
    
    active_prompt = body.recommendation_goal_prompt

    from worker.recommender import Recommender, SimilarityFilters
    applied_intent = None
    parser = None
    try:
        parser = RecommendationIntentParser(supabase=supabase)
        applied_intent = parser.parse(
            goal_prompt=active_prompt,
            upload_type_hint=body.upload_type_hint or item.get("upload_type_hint") or item.get("category"),
            explicit_target_category=body.target_category,
            fallback_source_category=item.get("category"),
        )
    except Exception:
        applied_intent = None

    final_occasion = body.occasion or ((applied_intent or {}).get("occasion"))
    explicit_target_category = body.target_category or ((applied_intent or {}).get("target_category"))
    strategy_mode = "prompt_refined_mode" if explicit_target_category or active_prompt else "default_strategy_mode"
    desired_count = (applied_intent or {}).get("desired_count")
    user_gender = _get_user_gender(req)
    
    if not user_gender:
        inferred = infer_gender("", item.get("category") or "", "")
        if inferred in {"women's", "female"}:
            user_gender = "female"
        elif inferred in {"men's", "male"}:
            user_gender = "male"
            
    intent_model = getattr(parser, "model", None) if parser else None
    user_gender_scope = [user_gender, "unisex"] if user_gender in {"male", "female"} else ([user_gender] if user_gender else [])

    if applied_intent and applied_intent.get("needs_clarification") and not (body.target_category or (applied_intent or {}).get("target_category")):
        create_recommendation_run(
            supabase,
            user_id=user_id,
            flow="outfit_builder",
            status="clarification_required",
            base_wardrobe_item_id=body.base_item_id,
            base_item_category=item.get("category"),
            requested_prompt=active_prompt,
            parsed_intent=applied_intent,
            user_gender_scope=user_gender_scope,
            target_category=None,
            occasion=final_occasion,
            max_price=(applied_intent or {}).get("max_price"),
            compatibility_mode=True,
            strict_gender=True,
            strict_category=True,
            retrieval_metadata={"reason": "ambiguous_intent"},
            intent_model=intent_model,
        )
        return {
            "base_item": {
                "id": item.get("id"),
                "category": item.get("category"),
                "image_url": item.get("mask_url") or item.get("image_url"),
            },
            "target_category": None,
            "occasion": final_occasion,
            "items": [],
            "total": 0,
            "applied_intent": {
                "target_category": None,
                "color": (applied_intent or {}).get("color"),
                "fit_type": (applied_intent or {}).get("fit_type"),
                "max_price": (applied_intent or {}).get("max_price"),
                "desired_count": desired_count,
                "occasion": final_occasion,
                "query_text": (applied_intent or {}).get("query_text"),
                "upload_category": (applied_intent or {}).get("upload_category"),
                "source": (applied_intent or {}).get("source"),
                "confidence": (applied_intent or {}).get("confidence"),
                "needs_clarification": True,
                "ambiguity_reason": (applied_intent or {}).get("ambiguity_reason"),
                "clarification_question": (applied_intent or {}).get("clarification_question"),
                "clarification_candidates": (applied_intent or {}).get("clarification_candidates") or [],
            },
        }
    rec = Recommender(supabase, user_id=user_id)
    filters = SimilarityFilters(
        color=body.color or ((applied_intent or {}).get("color")),
        max_price=body.max_price or ((applied_intent or {}).get("max_price")),
        fit_type=(applied_intent or {}).get("fit_type"),
        category=body.target_category or ((applied_intent or {}).get("target_category")),
        use_live_web=body.use_live_web,
        user_gender=user_gender,
        intent_query=(applied_intent or {}).get("query_text"),
        occasion=final_occasion,
        strict_gender=True,
        strict_category=True,
        compatibility_mode=True,
        style_goal=body.recommendation_goal_prompt or (applied_intent or {}).get("query_text") or matching_strategy,
    )
    run_id = create_recommendation_run(
        supabase,
        user_id=user_id,
        flow="outfit_builder",
        status="started",
        base_wardrobe_item_id=body.base_item_id,
        base_item_category=item.get("category"),
        requested_prompt=active_prompt,
        parsed_intent=applied_intent,
        user_gender_scope=user_gender_scope,
        target_category=filters.category,
        occasion=final_occasion,
        max_price=filters.max_price,
        compatibility_mode=filters.compatibility_mode,
        strict_gender=filters.strict_gender,
        strict_category=filters.strict_category,
        retrieval_metadata={
            "use_live_web": bool(body.use_live_web),
            "strategy_mode": strategy_mode,
            "preferred_target_categories": preferred_target_categories,
        },
        ranker_version="recommender_v2_compatibility",
        intent_model=intent_model,
    )
    try:
        request_limit = desired_count if isinstance(desired_count, int) and desired_count > 0 else body.limit
        raw_results = rec.find_similar(body.base_item_id, limit=max(1, min(request_limit, 50)), filters=filters)
    except Exception as e:
        update_recommendation_run(supabase, run_id, status="failed", error_message=str(e)[:500])
        raise
    trace = rec.get_last_trace()

    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    measurements = measurements_rows[0] if measurements_rows else {}
    fit_profile = _safe_single(supabase, "user_fit_profiles", "*", user_id=user_id) or {}

    cards = []
    for r in raw_results:
        # Do not surface obviously weak matches; fewer results is better than noisy results.
        if (r.rerank_score is not None and float(r.rerank_score) <= 0) or (r.similarity_score is not None and float(r.similarity_score) < -0.05):
            continue
        size_info = _derive_size_recommendation(measurements, r.category, _fit_profile_summary(measurements, fit_profile))
        style_match_score = (r.compatibility or {}).get("style_match_score")
        display_match = _display_match_score(
            r.rerank_score,
            r.similarity_score,
            style_match_score=style_match_score,
            compatibility_mode=True,
        )
        if display_match <= 0:
            continue
        cards.append({
            "product_id": r.product_id,
            "source_id": r.source_id,
            "name": r.name,
            "brand": r.brand,
            "category": r.category,
            "gender": r.gender,
            "price": r.price,
            "image_url": r.image_url,
            "buy_url": r.buy_url,
            "source_type": r.source_type,
            "match_score": display_match,
            "visual_similarity_score": max(0.0, min(1.0, float(r.similarity_score or 0.0))),
            "ranking_score": r.rerank_score,
            "fit_note": r.fit_note,
            "style_tags": r.style_tags,
            "occasion_tags": r.occasion_tags,
            "stylist_explanation": r.stylist_explanation,
            "size_recommendation": size_info,
            "profile_size_recommendation": size_info,
            "confidence_dimensions": r.confidence_dimensions or {},
            "compatibility": r.compatibility or {},
            "reasoning_quality": (r.compatibility or {}).get("reasoning_quality") or {},
            "reasons": [rr if isinstance(rr, dict) else rr.to_dict() for rr in r.reasons],
        })

    if run_id:
        final_reason_map = {
            (r.product_id, r.source_id): [rr if isinstance(rr, dict) else rr.to_dict() for rr in r.reasons]
            for r in raw_results
        }
        trace_rows = []
        for row in (trace.get("retrieved") or []):
            trace_rows.append({**row, "stage": "retrieved"})
        for row in (trace.get("rejected") or []):
            trace_rows.append({**row, "stage": row.get("stage") or "filtered_out"})
        for rank, row in enumerate((trace.get("final") or []), start=1):
            trace_rows.append({
                **row,
                "stage": "final",
                "candidate_rank": rank,
                "reasons": final_reason_map.get((row.get("product_id"), row.get("source_id")), []),
            })
        insert_recommendation_candidates(supabase, run_id=run_id, user_id=user_id, rows=trace_rows)
        update_recommendation_run(
            supabase,
            run_id,
            status="completed",
            retrieval_metadata={
                "use_live_web": bool(body.use_live_web),
                "strategy_mode": strategy_mode,
                "preferred_target_categories": preferred_target_categories,
                "counts": trace.get("counts") or {},
                "target_categories": trace.get("target_categories") or [],
                "retrieved_by_target_category": trace.get("retrieved_by_target_category") or {},
                "desired_count": desired_count,
                "returned_count": len(cards),
            },
        )

    cards = enrich_product_cards(supabase, cards, user_id=user_id)
    for card in cards:
        brand_chart = card.get("size_recommendation_by_brand_chart")
        if isinstance(brand_chart, dict) and brand_chart.get("recommended_size"):
            if card.get("size_recommendation") and not card.get("profile_size_recommendation"):
                card["profile_size_recommendation"] = card.get("size_recommendation")
            card["size_recommendation"] = brand_chart
            card["sizing_confidence_source_label"] = (
                brand_chart.get("sizing_confidence_source")
                or card.get("sizing_confidence_source_label")
                or "Brand chart"
            )
    cards = decorate_recommendation_cards(cards)
    
    group_by_category = not bool(filters.category)
    grouped_cards = build_outfit_groups(cards, group_by_category=group_by_category)

    final_unique_items = []
    seen = set()
    for g in grouped_cards:
        for c in g.get("items", []):
            cid = c.get("product_id")
            if cid not in seen:
                final_unique_items.append(c)
                seen.add(cid)

    return {
        "base_item": {
            "id": item.get("id"),
            "category": item.get("category"),
            "image_url": item.get("mask_url") or item.get("image_url"),
        },
        "target_category": filters.category,
        "occasion": final_occasion,
        "items": final_unique_items,
        "groups": grouped_cards,
        "total": len(final_unique_items),
            "applied_intent": {
                "target_category": filters.category,
                "color": filters.color,
                "fit_type": filters.fit_type,
                "max_price": filters.max_price,
                "desired_count": desired_count,
                "occasion": final_occasion,
                "query_text": filters.intent_query,
                "upload_category": (applied_intent or {}).get("upload_category"),
                "source": (applied_intent or {}).get("source"),
                "confidence": (applied_intent or {}).get("confidence"),
                "needs_clarification": (applied_intent or {}).get("needs_clarification"),
                "ambiguity_reason": (applied_intent or {}).get("ambiguity_reason"),
                "clarification_question": (applied_intent or {}).get("clarification_question"),
                "clarification_candidates": (applied_intent or {}).get("clarification_candidates") or [],
            } if applied_intent else None,
    }


@router.post("/fit-feedback")
async def submit_fit_feedback(req: Request, body: FitFeedbackRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)

    measurements_rows = _safe_table_select(supabase, "user_measurements", "*", user_id=user_id)
    measurements_rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    m = measurements_rows[0] if measurements_rows else {}

    payload = {
        "user_id": user_id,
        "product_id": body.product_id,
        "recommended_size": body.recommended_size,
        "actual_fit": body.actual_fit,
        "user_measurements_snapshot": {
            k: m.get(k) for k in ["height", "weight", "chest", "waist", "hips", "inseam", "shoulder_width"]
        },
        "product_measurements_snapshot": body.product_measurements_snapshot or {},
    }
    try:
        supabase.table("user_fit_feedback").insert(payload).execute()
    except Exception as e:
        logger.error("fit feedback save failed: %s", e)
        raise HTTPException(status_code=500, detail="Failed to save fit feedback")
    return {"saved": True}


@router.post("/product-view")
async def record_product_view(req: Request, body: ProductViewRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    payload = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "product_id": body.product_id,
        "viewed_at": _utcnow_iso(),
    }
    _safe_insert(supabase, "user_recent_views", payload)
    return {"ok": True, "product_id": body.product_id}


@router.get("/saved-products")
async def get_saved_products(req: Request):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    # Pagination parameters
    page: int = int(req.query_params.get("page", 1))
    page_size: int = int(req.query_params.get("page_size", 20))
    offset = (page - 1) * page_size
    limit = page_size

    rows = (
        supabase.table("user_product_lists")
        .select("id,product_id,list_type,position,created_at,updated_at")
        .eq("user_id", user_id)
        .order("list_type")
        .order("position")
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
        .data
        or []
    )
    if not rows:
        return {"bookmarks": [], "compare": [], "bookmark_ids": [], "compare_ids": []}
    product_ids = list(dict.fromkeys([str(r.get("product_id")) for r in rows if r.get("product_id")]))
    products_map: dict[str, dict[str, Any]] = {}
    if product_ids:
        try:
            prows = (
                supabase.table("products")
                .select("id,name,brand,category,category_override,gender,gender_override,price,currency,primary_image_url,source_url")
                .in_("id", product_ids)
                .execute()
                .data
                or []
            )
            products_map = {str(x.get("id")): x for x in prows if x.get("id")}
        except Exception:
            products_map = {}
    grouped: dict[str, list[dict[str, Any]]] = {"bookmark": [], "compare": []}
    for row in rows:
        pid = str(row.get("product_id") or "")
        p = products_map.get(pid) or {}
        item = {
            "id": row.get("id"),
            "product_id": pid,
            "list_type": row.get("list_type"),
            "position": row.get("position"),
            "created_at": row.get("created_at"),
            "name": p.get("name"),
            "brand": p.get("brand"),
            "category": p.get("category_override") or p.get("category"),
            "gender": p.get("gender_override") or p.get("gender"),
            "price": p.get("price"),
            "currency": p.get("currency") or "USD",
            "primary_image_url": p.get("primary_image_url"),
            "source_url": p.get("source_url"),
            "source_type": "catalog",
        }
        lt = str(row.get("list_type") or "bookmark")
        grouped.setdefault(lt, []).append(item)
    return {
        "bookmarks": grouped.get("bookmark", []),
        "compare": grouped.get("compare", [])[:3],
        "bookmark_ids": [x["product_id"] for x in grouped.get("bookmark", []) if x.get("product_id")],
        "compare_ids": [x["product_id"] for x in grouped.get("compare", []) if x.get("product_id")][:3],
    }


@router.post("/saved-products/toggle")
async def toggle_saved_product(req: Request, body: SavedProductToggleRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    list_type = (body.list_type or "bookmark").strip().lower()
    if list_type not in {"bookmark", "compare"}:
        raise HTTPException(status_code=400, detail="Invalid list_type")
    # Ensure product exists.
    exists = (
        supabase.table("products")
        .select("id")
        .eq("id", body.product_id)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not exists:
        raise HTTPException(status_code=404, detail="Product not found")

    existing = (
        supabase.table("user_product_lists")
        .select("id,position")
        .eq("user_id", user_id)
        .eq("product_id", body.product_id)
        .eq("list_type", list_type)
        .limit(1)
        .execute()
        .data
        or []
    )
    if existing:
        supabase.table("user_product_lists").delete().eq("id", existing[0]["id"]).execute()
        return {"ok": True, "saved": False, "list_type": list_type}

    position = None
    if list_type == "compare":
        current = (
            supabase.table("user_product_lists")
            .select("id,position,product_id")
            .eq("user_id", user_id)
            .eq("list_type", "compare")
            .order("position")
            .order("created_at")
            .limit(10)
            .execute()
            .data
            or []
        )
        if len(current) >= 3:
            # drop oldest compare row to preserve max 3
            to_drop = current[0]
            supabase.table("user_product_lists").delete().eq("id", to_drop["id"]).execute()
            current = current[1:]
        position = max([int(x.get("position") or 0) for x in current] + [0]) + 1
    payload = {
        "user_id": user_id,
        "product_id": body.product_id,
        "list_type": list_type,
        "position": position,
        "updated_at": _utcnow_iso(),
    }
    supabase.table("user_product_lists").upsert(payload, on_conflict="user_id,product_id,list_type").execute()
    return {"ok": True, "saved": True, "list_type": list_type}


@router.put("/saved-products/compare")
async def sync_compare_products(req: Request, body: SavedCompareSyncRequest):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    product_ids = [str(x).strip() for x in (body.product_ids or []) if str(x).strip()][:3]
    # Replace compare list for this user.
    try:
        supabase.table("user_product_lists").delete().eq("user_id", user_id).eq("list_type", "compare").execute()
    except Exception as e:
        logger.info("compare list clear skipped: %s", e)
    if product_ids:
        rows = []
        for i, pid in enumerate(product_ids, start=1):
            rows.append({
                "user_id": user_id,
                "product_id": pid,
                "list_type": "compare",
                "position": i,
                "updated_at": _utcnow_iso(),
            })
        try:
            supabase.table("user_product_lists").insert(rows).execute()
        except Exception as e:
            logger.info("compare list sync insert skipped: %s", e)
    return {"ok": True, "compare_ids": product_ids}


@router.get("/admin/recommendation-qa/runs")
async def admin_recommendation_qa_runs(
    req: Request,
    limit: int = 30,
    flow: Optional[str] = None,
    status: Optional[str] = None,
):
    _require_internal_admin(req)
    supabase = req.state.supabase
    q = (
        supabase.table("recommendation_runs")
        .select("id,user_id,flow,status,base_wardrobe_item_id,base_item_category,requested_prompt,parsed_intent,target_category,occasion,max_price,compatibility_mode,strict_gender,strict_category,retrieval_metadata,ranker_version,intent_model,created_at,completed_at,error_message")
        .order("created_at", desc=True)
        .limit(max(1, min(limit, 200)))
    )
    if flow:
        q = q.eq("flow", flow)
    if status:
        q = q.eq("status", status)
    runs = q.execute().data or []

    run_ids = [str(r.get("id")) for r in runs if r.get("id")]
    candidate_counts: dict[str, dict[str, int]] = {}
    if run_ids:
        try:
            rows = (
                supabase.table("recommendation_candidates")
                .select("run_id,stage,filtered_out")
                .in_("run_id", run_ids)
                .limit(5000)
                .execute()
                .data
                or []
            )
            for row in rows:
                rid = str(row.get("run_id") or "")
                if not rid:
                    continue
                cc = candidate_counts.setdefault(rid, {"retrieved": 0, "filtered_out": 0, "final": 0})
                stage = str(row.get("stage") or "retrieved")
                if row.get("filtered_out") or stage == "filtered_out":
                    cc["filtered_out"] += 1
                elif stage == "final":
                    cc["final"] += 1
                else:
                    cc["retrieved"] += 1
        except Exception as e:
            logger.info("admin QA candidate count summary skipped: %s", e)
    for run in runs:
        run["candidate_counts"] = candidate_counts.get(str(run.get("id") or ""), {"retrieved": 0, "filtered_out": 0, "final": 0})
    return {"items": runs, "total": len(runs)}


@router.get("/admin/recommendation-qa/runs/{run_id}")
async def admin_recommendation_qa_run_detail(req: Request, run_id: str):
    _require_internal_admin(req)
    supabase = req.state.supabase
    run_rows = (
        supabase.table("recommendation_runs")
        .select("*")
        .eq("id", run_id)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not run_rows:
        raise HTTPException(status_code=404, detail="Recommendation run not found")
    run = run_rows[0]
    source_strategy = None
    base_wardrobe_item_id = run.get("base_wardrobe_item_id")
    if base_wardrobe_item_id:
        try:
            w_rows = (
                supabase.table("user_wardrobe")
                .select("id,category,landmarks")
                .eq("id", base_wardrobe_item_id)
                .limit(1)
                .execute()
                .data
                or []
            )
            if w_rows:
                landmarks = w_rows[0].get("landmarks") or {}
                visual_profile = (landmarks or {}).get("visual_profile") if isinstance(landmarks, dict) else {}
                vision = (visual_profile or {}).get("vision_analysis") if isinstance(visual_profile, dict) else {}
                if isinstance(vision, dict):
                    source_strategy = {
                        "category": w_rows[0].get("category"),
                        "source_descriptor": vision.get("source_descriptor"),
                        "garment_breakdown": vision.get("garment_breakdown"),
                        "matching_strategy": vision.get("matching_strategy"),
                        "structured_strategy": vision.get("structured_strategy") or {},
                    }
        except Exception as e:
            logger.info("admin QA source strategy fetch skipped: %s", e)
    cand_rows = (
        supabase.table("recommendation_candidates")
        .select("*")
        .eq("run_id", run_id)
        .order("stage")
        .order("candidate_rank")
        .limit(2000)
        .execute()
        .data
        or []
    )
    filtered = [c for c in cand_rows if c.get("filtered_out") or str(c.get("stage") or "") == "filtered_out"]
    final = [c for c in cand_rows if str(c.get("stage") or "") == "final" and not c.get("filtered_out")]
    retrieved = [c for c in cand_rows if str(c.get("stage") or "") == "retrieved"]

    reason_counts: dict[str, int] = {}
    for c in filtered:
        rr = c.get("rejection_reasons") or []
        if isinstance(rr, str):
            rr = [rr]
        for reason in rr:
            key = str(reason)
            reason_counts[key] = reason_counts.get(key, 0) + 1

    why_not = []
    for reason, count in sorted(reason_counts.items(), key=lambda x: x[1], reverse=True):
        samples = [
            {
                "product_id": x.get("product_id"),
                "name": x.get("candidate_name"),
                "brand": x.get("candidate_brand"),
                "category": x.get("candidate_category"),
                "gender": x.get("candidate_gender"),
            }
            for x in filtered
            if reason in (x.get("rejection_reasons") or [])
        ][:5]
        why_not.append({"reason": reason, "count": count, "samples": samples})

    return {
        "run": run,
        "source_strategy": source_strategy,
        "summary": {
            "retrieved": len(retrieved),
            "filtered_out": len(filtered),
            "final": len(final),
            "top_rejection_reasons": why_not[:10],
        },
        "why_not_shown": why_not[:20],
        "candidates": {
            "final": final,
            "filtered_out": filtered[:200],
            "retrieved": retrieved[:200],
        },
    }


# ---------------------------------------------------------------------------
# Affiliate feed ingestion scaffolding (credentials pending)
# ---------------------------------------------------------------------------

NETWORK_ENV_MAP = {
    "rakuten": ["RAKUTEN_ADVERTISING_API_KEY", "RAKUTEN_ADVERTISING_API_SECRET"],
    "sharesale": ["SHAREASALE_API_TOKEN", "SHAREASALE_AFFILIATE_ID"],
    "cj": ["CJ_PERSONAL_ACCESS_TOKEN", "CJ_WEBSITE_ID"],
}


@router.get("/affiliate/status")
async def affiliate_status(req: Request):
    _get_user_id(req)
    supabase = req.state.supabase
    configs = _safe_table_select(
        supabase,
        "affiliate_network_accounts",
        "network,applied,status,approved,notes,last_sync_at,retailer_count",
    )
    by_network = {str(r.get("network", "")).lower(): r for r in configs}

    networks = []
    for network in ["rakuten", "sharesale", "cj"]:
        envs = NETWORK_ENV_MAP.get(network, [])
        creds_ready = all(bool(os.getenv(k)) for k in envs) if envs else False
        row = by_network.get(network, {})
        networks.append({
            "network": network,
            "applied": bool(row.get("applied") or row.get("status") in {"applied", "approved", "active"} or row.get("approved")),
            "approved": bool(row.get("approved") or row.get("status") in {"approved", "active"}),
            "credentials_ready": creds_ready,
            "status": row.get("status") or ("configured" if creds_ready else "pending"),
            "retailer_count": row.get("retailer_count") or 0,
            "last_sync_at": row.get("last_sync_at"),
            "notes": row.get("notes"),
            "required_env": envs,
        })

    offers_summary = _safe_table_select(
        supabase,
        "affiliate_feed_offers",
        "retailer,network,updated_at",
    )
    retailer_count = len({(r.get("retailer") or "").lower() for r in offers_summary if r.get("retailer")})
    return {
        "networks": networks,
        "offers_imported": len(offers_summary),
        "retailers_imported": retailer_count,
        "supports_manual_csv_seed": True,
        "supports_manual_json_seed": True,
    }


@router.put("/affiliate/network/{network}")
async def update_affiliate_network(req: Request, network: str, body: AffiliateNetworkAccountUpdateRequest):
    supabase = req.state.supabase
    _get_user_id(req)
    nw = (network or "").strip().lower()
    if nw not in NETWORK_ENV_MAP:
        raise HTTPException(status_code=400, detail="Unsupported network")

    existing = _safe_single(supabase, "affiliate_network_accounts", "*", network=nw) or {}
    payload = {
        "network": nw,
        "applied": body.applied if body.applied is not None else bool(existing.get("applied", False)),
        "approved": body.approved if body.approved is not None else bool(existing.get("approved", False)),
        "status": body.status or existing.get("status") or "pending",
        "notes": body.notes if body.notes is not None else existing.get("notes"),
        "retailer_count": body.retailer_count if body.retailer_count is not None else int(existing.get("retailer_count") or 0),
        "last_sync_at": existing.get("last_sync_at"),
        "updated_at": _utcnow_iso(),
    }
    _safe_upsert(supabase, "affiliate_network_accounts", payload, on_conflict="network")
    return {"saved": True, "network": nw, "account": payload}


@router.post("/affiliate/import-jobs")
async def create_affiliate_import_job(req: Request, network: str = Form(...), source_url: Optional[str] = Form(None)):
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    nw = network.strip().lower()
    if nw not in {"rakuten", "sharesale", "cj"}:
        raise HTTPException(status_code=400, detail="Unsupported network")

    envs = NETWORK_ENV_MAP.get(nw, [])
    creds_ready = all(bool(os.getenv(k)) for k in envs)
    job_id = str(uuid.uuid4())
    payload = {
        "id": job_id,
        "user_id": user_id,
        "network": nw,
        "status": "queued" if creds_ready else "blocked_missing_credentials",
        "source_url": source_url,
        "created_at": _utcnow_iso(),
        "updated_at": _utcnow_iso(),
        "metadata": {"required_env": envs, "creds_ready": creds_ready},
    }
    _safe_insert(supabase, "affiliate_import_jobs", payload)
    return {
        "job_id": job_id,
        "network": nw,
        "status": payload["status"],
        "credentials_ready": creds_ready,
        "required_env": envs,
        "message": "Credentials required before live importer can run" if not creds_ready else "Importer job queued",
    }


@router.post("/affiliate/run-import/{network}")
async def run_affiliate_import(req: Request, network: str, body: AffiliateRunImportRequest):
    """
    Provider-specific importer scaffolding.
    - Uses provider adapters when credentials are available.
    - Persists normalized offers into affiliate_feed_offers.
    - Falls back to a clear blocked response when credentials are missing.
    """
    supabase = req.state.supabase
    user_id = _get_user_id(req)
    nw = (network or "").strip().lower()
    if nw not in NETWORK_ENV_MAP:
        raise HTTPException(status_code=400, detail="Unsupported network")

    envs = NETWORK_ENV_MAP[nw]
    creds_ready = all(bool(os.getenv(k)) for k in envs)
    job_id = str(uuid.uuid4())
    _safe_insert(supabase, "affiliate_import_jobs", {
        "id": job_id,
        "user_id": user_id,
        "network": nw,
        "status": "running" if creds_ready else "blocked_missing_credentials",
        "source_url": body.source_url,
        "metadata": {"dry_run": body.dry_run, "max_items": body.max_items, "retailer": body.retailer},
        "created_at": _utcnow_iso(),
        "updated_at": _utcnow_iso(),
    })
    if not creds_ready:
        return {
            "job_id": job_id,
            "network": nw,
            "status": "blocked_missing_credentials",
            "required_env": envs,
            "inserted": 0,
            "message": "Importer scaffold is ready. Add credentials to run live feed imports.",
        }

    try:
        from worker.affiliate_importers import import_network_feed

        offers = import_network_feed(
            network=nw,
            source_url=body.source_url,
            retailer=body.retailer,
            max_items=max(1, min(body.max_items, 5000)),
        )
        if body.dry_run:
            _safe_upsert(supabase, "affiliate_import_jobs", {
                "id": job_id,
                "user_id": user_id,
                "network": nw,
                "status": "completed",
                "updated_at": _utcnow_iso(),
                "completed_at": _utcnow_iso(),
                "metadata": {"dry_run": True, "fetched": len(offers)},
            })
            return {
                "job_id": job_id,
                "network": nw,
                "status": "completed",
                "dry_run": True,
                "fetched": len(offers),
                "sample": offers[:5],
            }

        inserted = 0
        seen_retailers: set[str] = set()
        for offer in offers:
            retailer = str(offer.get("retailer") or body.retailer or "unknown").strip()
            if retailer:
                seen_retailers.add(retailer.lower())
            payload = {
                "id": str(uuid.uuid4()),
                "network": nw,
                "retailer": retailer,
                "external_sku": str(offer.get("external_sku") or offer.get("sku") or uuid.uuid4()),
                "name": offer.get("name"),
                "category": offer.get("category"),
                "gender": offer.get("gender"),
                "price": offer.get("price"),
                "currency": offer.get("currency") or "USD",
                "image_url": offer.get("image_url"),
                "product_url": offer.get("product_url"),
                "description": offer.get("description"),
                "commission_rate": offer.get("commission_rate"),
                "status": "active",
                "source_label": f"{nw}_api",
                "raw_payload": offer.get("raw_payload") or offer,
                "updated_at": _utcnow_iso(),
            }
            if payload["name"] and payload["retailer"]:
                if _safe_upsert(supabase, "affiliate_feed_offers", payload, on_conflict="network,retailer,external_sku") is not None:
                    inserted += 1

        _safe_upsert(supabase, "affiliate_network_accounts", {
            "network": nw,
            "applied": True,
            "approved": True,
            "status": "active",
            "retailer_count": len(seen_retailers),
            "last_sync_at": _utcnow_iso(),
            "updated_at": _utcnow_iso(),
        }, on_conflict="network")

        _safe_upsert(supabase, "affiliate_import_jobs", {
            "id": job_id,
            "user_id": user_id,
            "network": nw,
            "status": "completed",
            "updated_at": _utcnow_iso(),
            "completed_at": _utcnow_iso(),
            "metadata": {"inserted": inserted, "fetched": len(offers)},
        })
        return {"job_id": job_id, "network": nw, "status": "completed", "inserted": inserted, "fetched": len(offers)}
    except Exception as e:
        _safe_upsert(supabase, "affiliate_import_jobs", {
            "id": job_id,
            "user_id": user_id,
            "network": nw,
            "status": "failed",
            "updated_at": _utcnow_iso(),
            "completed_at": _utcnow_iso(),
            "error_message": str(e)[:1000],
        })
        raise HTTPException(status_code=500, detail=f"Affiliate import failed: {e}")


@router.post("/affiliate/import-manual-json")
async def import_affiliate_manual_json(req: Request, body: AffiliateManualImportRequest):
    supabase = req.state.supabase
    _get_user_id(req)
    if not body.items:
        raise HTTPException(status_code=400, detail="No items provided")

    inserted = 0
    for item in body.items[:5000]:
        payload = {
            "id": str(uuid.uuid4()),
            "network": item.network.lower(),
            "retailer": item.retailer,
            "external_sku": item.sku,
            "name": item.name,
            "category": item.category,
            "gender": item.gender,
            "price": item.price,
            "currency": item.currency,
            "image_url": item.image_url,
            "product_url": item.product_url,
            "description": item.description,
            "commission_rate": item.commission_rate,
            "status": "active",
            "source_label": body.source_label,
            "raw_payload": item.source_payload or {},
            "updated_at": _utcnow_iso(),
        }
        if _safe_upsert(supabase, "affiliate_feed_offers", payload, on_conflict="network,retailer,external_sku") is not None:
            inserted += 1
    return {"inserted": inserted, "received": len(body.items)}


@router.post("/affiliate/import-manual-csv")
async def import_affiliate_manual_csv(
    req: Request,
    network: str = Form(...),
    retailer: str = Form(...),
    file: UploadFile = File(...),
):
    supabase = req.state.supabase
    _get_user_id(req)
    raw = await file.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text))

    inserted = 0
    for idx, row in enumerate(reader):
        if idx >= 10000:
            break
        name = row.get("name") or row.get("product_name") or row.get("title")
        sku = row.get("sku") or row.get("id") or row.get("product_id") or f"row-{idx}"
        if not name:
            continue
        price = None
        for k in ("price", "sale_price", "current_price"):
            if row.get(k):
                try:
                    price = float(str(row[k]).replace("$", "").replace(",", "").strip())
                    break
                except Exception:
                    pass
        payload = {
            "id": str(uuid.uuid4()),
            "network": network.lower().strip(),
            "retailer": retailer,
            "external_sku": str(sku),
            "name": str(name),
            "category": row.get("category") or row.get("product_category"),
            "gender": row.get("gender"),
            "price": price,
            "currency": row.get("currency") or "USD",
            "image_url": row.get("image_url") or row.get("image") or row.get("thumbnail"),
            "product_url": row.get("product_url") or row.get("url") or row.get("link"),
            "description": row.get("description"),
            "commission_rate": None,
            "status": "active",
            "source_label": f"manual_csv:{file.filename}",
            "raw_payload": row,
            "updated_at": _utcnow_iso(),
        }
        if _safe_upsert(supabase, "affiliate_feed_offers", payload, on_conflict="network,retailer,external_sku") is not None:
            inserted += 1

    return {"inserted": inserted, "retailer": retailer, "network": network.lower().strip()}


@router.get("/affiliate/offers")
async def list_affiliate_offers(req: Request, limit: int = 100, network: Optional[str] = None):
    supabase = req.state.supabase
    _get_user_id(req)
    try:
        q = supabase.table("affiliate_feed_offers").select(
            "id,network,retailer,external_sku,name,category,gender,price,currency,image_url,product_url,status,updated_at",
            count="exact",
        )
        if network:
            q = q.eq("network", network.lower())
        resp = q.order("updated_at", desc=True).limit(max(1, min(limit, 500))).execute()
        return {"items": resp.data or [], "total": resp.count or len(resp.data or [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list affiliate offers: {e}")
