from __future__ import annotations

from typing import Any


def _safe_float(v: Any) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except Exception:
        return None


def _label_for_score(score: float | None) -> str:
    s = _safe_float(score)
    if s is None:
        return "Unknown"
    if s >= 0.8:
        return "High"
    if s >= 0.6:
        return "Medium"
    return "Low"


def _confidence_dimensions_from_card(card: dict[str, Any]) -> dict[str, Any]:
    existing = card.get("confidence_dimensions")
    if isinstance(existing, dict) and existing:
        out = dict(existing)
        for key in ["fit", "style_match", "catalog", "review", "overall"]:
            v = out.get(key)
            if isinstance(v, dict) and "score" in v and "label" not in v:
                v["label"] = _label_for_score(v.get("score"))
        return out

    fit_score = _safe_float((card.get("confidence_summary") or {}).get("fit_confidence_score"))
    fit_score = fit_score if fit_score is not None else 0.45

    review_signal = (card.get("review_confidence_summary") or {}).get("tone")
    review_score = {"high": 0.88, "medium": 0.65, "low": 0.35}.get(str(review_signal or "").lower(), 0.45)

    av = card.get("availability_summary") or {}
    catalog_score = 0.65
    if av.get("is_stale"):
        catalog_score -= 0.18
    if av.get("in_stock") is True:
        catalog_score += 0.08
    if av.get("in_stock") is False:
        catalog_score -= 0.12
    if card.get("price_change_summary", {}).get("direction") == "down":
        catalog_score += 0.03
    catalog_score = max(0.0, min(1.0, catalog_score))

    style_score = _safe_float((card.get("compatibility") or {}).get("style_match_score"))
    if style_score is None:
        style_score = _safe_float(card.get("match_score"))
    style_score = max(0.0, min(1.0, float(style_score or 0.45)))

    overall = max(0.0, min(1.0, (0.35 * fit_score) + (0.3 * style_score) + (0.2 * catalog_score) + (0.15 * review_score)))

    def dim(score: float) -> dict[str, Any]:
        return {"score": round(score, 4), "label": _label_for_score(score)}

    return {
        "fit": dim(fit_score),
        "style_match": dim(style_score),
        "catalog": dim(catalog_score),
        "review": dim(review_score),
        "overall": dim(overall),
    }


def _build_size_guidance(card: dict[str, Any]) -> dict[str, Any] | None:
    profile_estimate = card.get("profile_size_recommendation") if isinstance(card.get("profile_size_recommendation"), dict) else None
    if not profile_estimate and isinstance(card.get("size_recommendation"), dict) and not isinstance(card.get("size_recommendation_by_brand_chart"), dict):
        profile_estimate = card.get("size_recommendation")
    brand_chart = card.get("size_recommendation_by_brand_chart") if isinstance(card.get("size_recommendation_by_brand_chart"), dict) else None

    if not profile_estimate and not brand_chart:
        return None

    chart_primary = None
    profile_primary = None
    if brand_chart and brand_chart.get("recommended_size"):
        chart_primary = {
            **brand_chart,
            "source_label": brand_chart.get("sizing_confidence_source") or card.get("sizing_confidence_source_label") or "Brand size chart",
            "source_type": "brand_chart",
        }
    if profile_estimate and profile_estimate.get("recommended_size"):
        profile_primary = {
            **profile_estimate,
            "source_label": profile_estimate.get("sizing_confidence_source") or "Estimated from your profile",
            "source_type": "profile_estimate",
        }

    chart_conf = _safe_float((chart_primary or {}).get("confidence")) or 0.0
    profile_conf = _safe_float((profile_primary or {}).get("confidence")) or 0.0

    primary = None
    if chart_primary and profile_primary:
        primary = chart_primary if chart_conf >= profile_conf else profile_primary
    else:
        primary = chart_primary or profile_primary

    if not primary:
        return None

    return {
        "primary": primary,
        "brand_chart": brand_chart if brand_chart and brand_chart.get("recommended_size") else None,
        "profile_estimate": profile_estimate if profile_estimate and profile_estimate.get("recommended_size") else None,
        "source_label": primary.get("source_label"),
        "has_conflict": bool(
            chart_primary and profile_primary
            and chart_primary.get("recommended_size")
            and profile_primary.get("recommended_size")
            and chart_primary.get("recommended_size") != profile_primary.get("recommended_size")
        ),
    }


def _one_line_why(card: dict[str, Any]) -> str | None:
    compat = card.get("compatibility") or {}
    detailed = str(compat.get("why_this_works") or card.get("stylist_explanation") or "").strip()
    if detailed:
        first = detailed.split("\n", 1)[0].strip()
        return first
    reasons = card.get("reasons") or []
    priority_types = {"color_harmony", "pattern_balance", "fit_balance", "occasion_alignment", "fabric_compatibility"}
    # Collect top priority reasons
    top_reasons = []
    for r in reasons:
        if isinstance(r, dict) and r.get("type") in priority_types and r.get("evidence"):
            top_reasons.append(str(r["evidence"]))
    # Fallback to compatibility keys
    for key in ["color_reason", "pattern_reason", "fit_reason", "occasion_reason", "fabric_reason"]:
        if compat.get(key) and len(top_reasons) < 3:
            top_reasons.append(str(compat[key]))
    # Use stylist explanation as last resort
    if not top_reasons and isinstance(card.get("stylist_explanation"), str) and card.get("stylist_explanation"):
        return str(card["stylist_explanation"]).strip()
    if top_reasons:
        # Join reasons with semicolon
        return "; ".join(top_reasons)
    # Include fit confidence only if no outfit reasoning exists
    fit_conf = None
    if "confidence_dimensions" in card:
        raw_fit = card["confidence_dimensions"].get("fit", {})
        if isinstance(raw_fit, dict):
            fit_conf = raw_fit
        else:
            raw_score = _safe_float(raw_fit)
            if raw_score is not None:
                fit_conf = {"score": raw_score, "label": _label_for_score(raw_score)}
    if fit_conf:
        label = fit_conf.get("label")
        score = fit_conf.get("score")
        if label and isinstance(score, (int, float)):
            return f"Fit: {label} ({int(score*100)}%)"
    if reasons and isinstance(reasons[0], dict):
        return str(reasons[0].get("evidence") or "").strip() or None
    return None


def _why_summary(card: dict[str, Any]) -> str | None:
    compat = card.get("compatibility") or {}
    detailed = str(compat.get("why_this_works") or card.get("stylist_explanation") or "").strip()
    if detailed:
        return detailed

    descriptor = str(
        compat.get("candidate_descriptor")
        or card.get("name")
        or card.get("category")
        or "this option"
    ).strip()

    color_reason = str(compat.get("color_reason") or "").strip()
    fit_reason = str(compat.get("fit_reason") or "").strip()
    occasion_reason = str(compat.get("occasion_reason") or compat.get("source_strategy_alignment_reason") or "").strip()

    parts = [p for p in [color_reason, fit_reason, occasion_reason] if p]
    if parts:
        trimmed = []
        for part in parts[:3]:
            text = part.strip()
            if text and text[-1] not in ".!?":
                text += "."
            trimmed.append(text)
        return " ".join(trimmed)

    if descriptor:
        return f"{descriptor.title()} is one of the cleaner matches for your source garment, with enough contrast to feel intentional without fighting the overall look."
    return None


def decorate_recommendation_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for card in cards:
        c = dict(card)
        c["confidence_dimensions"] = _confidence_dimensions_from_card(c)
        c["size_guidance"] = _build_size_guidance(c)
        c["why_this_works_line"] = _one_line_why(c)
        c["why_this_works_summary"] = _why_summary(c)
        out.append(c)
    return out


def _dedupe_products(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = (str(item.get("product_id") or ""), str(item.get("source_id") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def build_outfit_groups(cards: list[dict[str, Any]], group_by_category: bool = False) -> list[dict[str, Any]]:
    if not cards:
        return []
    deduped = _dedupe_products(cards)

    def sort_by(items: list[dict], path: tuple[str, ...], reverse: bool = True):
        def key_fn(x: dict[str, Any]) -> float:
            cur: Any = x
            for p in path:
                cur = cur.get(p) if isinstance(cur, dict) else None
            return float(cur or 0.0)
        return sorted(items, key=key_fn, reverse=reverse)

    groups = []
    
    if group_by_category:
        categories = {}
        for x in deduped:
            cat = str(x.get("category") or "pieces").strip().lower()
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(x)
            
        for cat, items in categories.items():
            overall = sort_by(items, ("confidence_dimensions", "overall", "score"))[:8]
            overall_keys = {(str(x.get("product_id") or ""), str(x.get("source_id") or "")) for x in overall}
            
            overall_prices = [float(x.get("price") or 0.0) for x in overall if x.get("price") is not None and float(x.get("price") or 0.0) > 0]
            price_ceiling = min(overall_prices) if overall_prices else float('inf')
            
            budget = sorted([
                x for x in items 
                if x.get("price") is not None 
                and float(x.get("price") or 0.0) < price_ceiling 
                and (str(x.get("product_id") or ""), str(x.get("source_id") or "")) not in overall_keys
            ], key=lambda x: float(x.get("price") or 0.0))[:6]
            
            if not budget:
                budget = sorted([x for x in items if x.get("price") is not None and (str(x.get("product_id") or ""), str(x.get("source_id") or "")) not in overall_keys], key=lambda x: float(x.get("price") or 0.0))[:6]

            if overall:
                groups.append({
                    "key": f"best_overall_{cat}", 
                    "title": f"Best overall suited - {cat.capitalize()}", 
                    "description": f"Best balance of style match, fit confidence, and catalog quality for {cat}.", 
                    "items": overall
                })
            if budget:
                groups.append({
                    "key": f"budget_{cat}", 
                    "title": f"Best budget picks - {cat.capitalize()}", 
                    "description": f"Lower-price {cat} that still meet your match constraints.", 
                    "items": budget
                })
    else:
        overall = sort_by(deduped, ("confidence_dimensions", "overall", "score"))[:8]
        overall_keys = {(str(x.get("product_id") or ""), str(x.get("source_id") or "")) for x in overall}
        
        overall_prices = [float(x.get("price") or 0.0) for x in overall if x.get("price") is not None and float(x.get("price") or 0.0) > 0]
        price_ceiling = min(overall_prices) if overall_prices else float('inf')

        budget = sorted([
            x for x in deduped 
            if x.get("price") is not None 
            and float(x.get("price") or 0.0) < price_ceiling 
            and (str(x.get("product_id") or ""), str(x.get("source_id") or "")) not in overall_keys
        ], key=lambda x: float(x.get("price") or 0.0))[:6]

        if not budget:
            budget = sorted([x for x in deduped if x.get("price") is not None and (str(x.get("product_id") or ""), str(x.get("source_id") or "")) not in overall_keys], key=lambda x: float(x.get("price") or 0.0))[:6]

        groups = [
            {"key": "best_overall", "title": "Stylish and best overall suited", "description": "Best balance of style match, fit confidence, and catalog quality.", "items": overall},
            {"key": "budget", "title": "Best budget picks", "description": "Lower-price options that still meet your match constraints.", "items": budget},
        ]
        
    return [g for g in groups if g["items"]]
