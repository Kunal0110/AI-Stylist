from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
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
    out: list[tuple[str, float]] = []
    for k, v in pairs:
        try:
            if v is not None:
                out.append((k, float(v)))
        except Exception:
            continue
    return out


def _fit_preference_for_category(fit_profile: Optional[dict[str, Any]], category: Optional[str]) -> Optional[str]:
    if not isinstance(fit_profile, dict):
        return None
    family = _category_family_for_sizing(category)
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


def _score_size_row(row_measurements: dict[str, float], anchors: list[tuple[str, float]], fit_preference: Optional[str] = None) -> tuple[float, list[str]]:
    aliases = {
        "shoulder_width": ["shoulder_width", "shoulder", "shoulders"],
        "chest": ["chest", "bust"],
        "hips": ["hips", "hip"],
    }
    
    # Strip any '_cm' or '_in' from row_measurement keys to help match
    clean_row_measurements = {}
    for k, v in row_measurements.items():
        clean_k = k.replace('_cm', '').replace('_in', '').strip()
        clean_row_measurements[clean_k] = v

    errs: list[float] = []
    used: list[str] = []
    for key, user_val in anchors:
        keys = aliases.get(key, [key])
        found = None
        for k in keys:
            if k in clean_row_measurements:
                found = clean_row_measurements[k]
                break
        if found is None or user_val <= 0:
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


def _recommend_size_from_measurement_rows(
    measurement_rows: list[dict[str, Any]],
    user_measurements: Optional[dict[str, Any]],
    category: Optional[str],
    *,
    source_label: str,
    fit_preference: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if not user_measurements or not measurement_rows:
        return None
    anchors = _size_anchor_candidates(category, user_measurements)
    if not anchors:
        return None
    best = None
    best_score = 999.0
    best_used: list[str] = []
    for row in measurement_rows:
        mm = _parse_measurements_map(row.get("measurements"))
        score, used = _score_size_row(mm, anchors, fit_preference)
        if score < best_score:
            best_score = score
            best = row
            best_used = used
    if not best or best_score >= 999:
        return None
    conf = max(0.25, min(0.95, 1.0 - best_score))
    return {
        "recommended_size": best.get("size"),
        "confidence": round(conf, 2),
        "confidence_label": "High" if conf >= 0.8 else ("Medium" if conf >= 0.6 else "Low"),
        "sizing_confidence_source": source_label,
        "confidence_reasons": [
            {"label": "Sizing source", "detail": source_label},
            {"label": "Measurements used", "detail": f"Used {', '.join(best_used)}." if best_used else "Used available body measurements."},
        ],
    }


def _last_checked_label(ts: Optional[str]) -> Optional[str]:
    dt = _parse_iso(ts)
    if not dt:
        return None
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = now - dt
    seconds = max(1, int(diff.total_seconds()))
    if seconds < 60:
        return "Updated just now"
    if seconds < 3600:
        mins = seconds // 60
        return f"Updated {mins}m ago"
    if seconds < 86400:
        hrs = seconds // 3600
        return f"Updated {hrs}h ago"
    days = seconds // 86400
    return f"Updated {days}d ago"


def _is_stale(ts: Optional[str], *, threshold_hours: int = 24) -> bool:
    dt = _parse_iso(ts)
    if not dt:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() > (threshold_hours * 3600)


def _measurement_confidence_label(score: Optional[float]) -> tuple[str, list[dict[str, str]]]:
    s = float(score or 0)
    if s >= 0.85:
        return "High", [{"label": "Fit data quality", "detail": "Strong measurement and fit signals are available for this item."}]
    if s >= 0.6:
        return "Medium", [{"label": "Fit data quality", "detail": "Guidance is based on estimated measurements and fit signals."}]
    if s > 0:
        return "Low", [{"label": "Fit data quality", "detail": "Only limited fit data is available for this item."}]
    return "Unknown", [{"label": "Fit data quality", "detail": "We do not have enough fit data yet."}]


def build_confidence_summary(cf_row: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not cf_row:
        return None
    fit_score = cf_row.get("measurement_reliability")
    fit_label, fit_reasons = _measurement_confidence_label(fit_score)
    rs = cf_row.get("return_summary") or {}
    return_label = None
    return_reasons: list[dict[str, str]] = []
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
        if rs.get("return_window_days"):
            return_reasons.append({"label": "Return window", "detail": f"{rs.get('return_window_days')}-day return window"})
        if rs.get("free_returns"):
            return_reasons.append({"label": "Return shipping", "detail": "Free returns available"})
        if rs.get("final_sale"):
            return_reasons.append({"label": "Final sale", "detail": "This item may not be returnable"})
    badges: list[str] = []
    if fit_score is not None:
        if float(fit_score) >= 0.85:
            badges.append("Strong fit guidance")
        elif float(fit_score) >= 0.6:
            badges.append("Estimated fit guidance")
    if return_label:
        badges.append(return_label)
    return {
        "fit_confidence_score": fit_score,
        "fit_confidence_label": fit_label if fit_score is not None else None,
        "fit_confidence_reasons": fit_reasons if fit_score is not None else [],
        "return_flexibility_label": return_label,
        "return_flexibility_reasons": return_reasons,
        "badges": badges,
    }


def build_review_summary(review_rows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not review_rows:
        return None
    total = len(review_rows)
    rating_values = [float(r.get("rating")) for r in review_rows if r.get("rating") is not None]
    avg_rating = round(sum(rating_values) / len(rating_values), 2) if rating_values else None
    counts = {
        "true_to_size": sum(1 for r in review_rows if r.get("true_to_size")),
        "runs_small": sum(1 for r in review_rows if r.get("runs_small")),
        "runs_large": sum(1 for r in review_rows if r.get("runs_large")),
        "fitted": sum(1 for r in review_rows if r.get("fitted")),
        "relaxed": sum(1 for r in review_rows if r.get("relaxed")),
        "oversized": sum(1 for r in review_rows if r.get("oversized")),
    }
    notes: list[str] = []
    if counts["true_to_size"] / total >= 0.4:
        notes.append("Most shoppers say it fits true to size.")
    if counts["runs_small"] / total >= 0.25:
        notes.append("Some shoppers say it runs small.")
    if counts["runs_large"] / total >= 0.25:
        notes.append("Some shoppers say it runs large.")
    if counts["relaxed"] / total >= 0.25:
        notes.append("Reviews often describe the fit as relaxed.")
    elif counts["fitted"] / total >= 0.25:
        notes.append("Reviews often describe the fit as fitted.")
    elif counts["oversized"] / total >= 0.2:
        notes.append("Reviews often describe the fit as oversized.")
    return {
        "review_count": total,
        "average_rating": avg_rating,
        "fit_signals": counts,
        "summary_lines": notes[:3],
    }


def build_review_confidence_summary(review_summary: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not review_summary:
        return None
    count = int(review_summary.get("review_count") or 0)
    if count >= 20:
        return {
            "label": "Strong review signal",
            "tone": "high",
            "detail": f"Based on {count} shopper reviews.",
        }
    if count >= 8:
        return {
            "label": "Moderate review signal",
            "tone": "medium",
            "detail": f"Based on {count} shopper reviews.",
        }
    if count > 0:
        return {
            "label": "Low review volume",
            "tone": "low",
            "detail": f"Only {count} shopper review{'s' if count != 1 else ''} so far.",
        }
    return None


def build_pros_watchouts(
    confidence_summary: Optional[dict[str, Any]],
    review_summary: Optional[dict[str, Any]],
    availability_summary: Optional[dict[str, Any]],
) -> Optional[dict[str, list[str]]]:
    pros: list[str] = []
    watchouts: list[str] = []

    if confidence_summary:
        fit_label = (confidence_summary.get("fit_confidence_label") or "").lower()
        returns_label = (confidence_summary.get("return_flexibility_label") or "").lower()
        if fit_label == "high":
            pros.append("Strong fit guidance available")
        elif fit_label == "low":
            watchouts.append("Fit guidance is limited")
        if returns_label == "easy returns":
            pros.append("Easy returns available")
        elif returns_label == "final sale risk":
            watchouts.append("Return policy may be restrictive")

    if review_summary:
        count = int(review_summary.get("review_count") or 0)
        fit_signals = review_summary.get("fit_signals") or {}
        if count >= 20:
            pros.append("Strong shopper review signal")
        elif 0 < count < 8:
            watchouts.append("Low review volume")
        if (fit_signals.get("true_to_size") or 0) >= max(2, int(0.4 * max(count, 1))):
            pros.append("Shoppers often report true-to-size fit")
        if (fit_signals.get("runs_small") or 0) >= max(2, int(0.25 * max(count, 1))):
            watchouts.append("Some shoppers say it runs small")
        if (fit_signals.get("runs_large") or 0) >= max(2, int(0.25 * max(count, 1))):
            watchouts.append("Some shoppers say it runs large")

    if availability_summary:
        in_stock = availability_summary.get("in_stock")
        if in_stock is True:
            pros.append("Currently in stock")
        elif in_stock is False:
            watchouts.append("Currently out of stock")
        if availability_summary.get("is_stale"):
            watchouts.append("Stock info may be stale")

    if not pros and not watchouts:
        return None
    return {
        "pros": pros[:4],
        "watchouts": watchouts[:4],
    }


def enrich_product_cards(
    supabase,
    items: list[dict[str, Any]],
    *,
    product_id_key: str = "product_id",
    user_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    if not items:
        return items
    pids = [str(i.get(product_id_key)) for i in items if i.get(product_id_key)]
    pids = list(dict.fromkeys(pids))
    if not pids:
        return items

    products_map: dict[str, dict[str, Any]] = {}
    try:
        rows = (
            supabase.table("products")
            .select("id,merged_ids,gender,gender_override,category,category_override,in_stock,availability_updated_at,price,currency")
            .in_("id", pids)
            .execute()
            .data
            or []
        )
        products_map = {str(r.get("id")): r for r in rows if r.get("id")}
    except Exception:
        products_map = {}

    cf_map: dict[str, dict[str, Any]] = {}
    try:
        rows = (
            supabase.table("confidence_facts")
            .select("product_id,measurement_reliability,measurement_source,return_summary")
            .in_("product_id", pids)
            .execute()
            .data
            or []
        )
        cf_map = {str(r.get("product_id")): r for r in rows if r.get("product_id")}
    except Exception:
        cf_map = {}

    # Price history (latest + previous)
    price_hist_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    try:
        rows = (
            supabase.table("product_price_history")
            .select("product_id,price,currency,observed_at")
            .in_("product_id", pids)
            .order("observed_at", desc=True)
            .limit(max(500, len(pids) * 6))
            .execute()
            .data
            or []
        )
        for r in rows:
            pid = str(r.get("product_id") or "")
            if pid and len(price_hist_map[pid]) < 4:
                price_hist_map[pid].append(r)
    except Exception:
        price_hist_map = defaultdict(list)

    availability_hist_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    try:
        rows = (
            supabase.table("product_availability_history")
            .select("product_id,in_stock,availability_status,observed_at")
            .in_("product_id", pids)
            .order("observed_at", desc=True)
            .limit(max(500, len(pids) * 6))
            .execute()
            .data
            or []
        )
        for r in rows:
            pid = str(r.get("product_id") or "")
            if pid and len(availability_hist_map[pid]) < 4:
                availability_hist_map[pid].append(r)
    except Exception:
        availability_hist_map = defaultdict(list)

    # Reviews via merged source ids
    merged_source_to_pid: dict[str, str] = {}
    for pid in pids:
        for sid in (products_map.get(pid, {}).get("merged_ids") or [])[:50]:
            merged_source_to_pid[str(sid)] = pid
    review_rows_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if merged_source_to_pid:
        try:
            source_ids = list(merged_source_to_pid.keys())
            rows = (
                supabase.table("product_reviews")
                .select("product_source_id,rating,true_to_size,runs_small,runs_large,fitted,relaxed,oversized")
                .in_("product_source_id", source_ids[:1000])
                .limit(2000)
                .execute()
                .data
                or []
            )
            for r in rows:
                pid = merged_source_to_pid.get(str(r.get("product_source_id")))
                if pid and len(review_rows_by_pid[pid]) < 250:
                    review_rows_by_pid[pid].append(r)
        except Exception:
            review_rows_by_pid = defaultdict(list)

    # Optional user measurements + sizing recommendations for cards.
    latest_user_measurements: Optional[dict[str, Any]] = None
    latest_fit_profile: Optional[dict[str, Any]] = None
    if user_id:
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
            latest_user_measurements = rows[0] if rows else None
        except Exception:
            latest_user_measurements = None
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
            latest_fit_profile = fit_rows[0] if fit_rows else None
        except Exception:
            latest_fit_profile = None

    product_measurement_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if pids and latest_user_measurements:
        try:
            rows = (
                supabase.table("product_measurements")
                .select("product_id,size,measurements,source,confidence")
                .in_("product_id", pids)
                .limit(max(800, len(pids) * 8))
                .execute()
                .data
                or []
            )
            for r in rows:
                pid = str(r.get("product_id") or "")
                if pid:
                    product_measurement_map[pid].append(r)
        except Exception:
            product_measurement_map = defaultdict(list)

    measurements_truth_rows: list[dict[str, Any]] = []
    if latest_user_measurements:
        try:
            measurements_truth_rows = (
                supabase.table("measurements_truth")
                .select("brand,category,gender,size_data,region,confidence_score,verified_at")
                .limit(500)
                .execute()
                .data
                or []
            )
        except Exception:
            measurements_truth_rows = []

    for item in items:
        pid = str(item.get(product_id_key) or "")
        if not pid:
            continue
        p = products_map.get(pid) or {}
        if p.get("gender_override") or p.get("gender"):
            item["gender"] = p.get("gender_override") or p.get("gender") or item.get("gender")
        if p.get("category_override") or p.get("category"):
            item["category"] = p.get("category_override") or p.get("category") or item.get("category")

        cf = cf_map.get(pid)
        if cf:
            item["confidence_summary"] = build_confidence_summary(cf)

        reviews = review_rows_by_pid.get(pid) or []
        if reviews:
            item["review_summary"] = build_review_summary(reviews)

        latest_av = (availability_hist_map.get(pid) or [None])[0] or {}
        latest_av_ts = latest_av.get("observed_at") or p.get("availability_updated_at")
        if latest_av or p:
            in_stock_value = latest_av.get("in_stock")
            if in_stock_value is None:
                in_stock_value = p.get("in_stock")
            stale = _is_stale(latest_av_ts, threshold_hours=24)
            item["availability_summary"] = {
                "in_stock": bool(in_stock_value) if in_stock_value is not None else None,
                "status": latest_av.get("availability_status"),
                "last_checked_at": latest_av_ts,
                "last_checked_label": _last_checked_label(latest_av_ts),
                "is_stale": stale,
                "freshness_label": "May be stale" if stale else "Fresh stock check",
                "stale_threshold_hours": 24,
            }

        hist = price_hist_map.get(pid) or []
        current = hist[0] if hist else None
        previous = hist[1] if len(hist) > 1 else None
        if current and previous and current.get("price") is not None and previous.get("price") is not None:
            try:
                cur = float(current["price"])
                prev = float(previous["price"])
                delta = round(cur - prev, 2)
                pct = round((delta / prev) * 100, 1) if prev else None
                item["price_change_summary"] = {
                    "changed": abs(delta) >= 0.01,
                    "direction": "up" if delta > 0 else ("down" if delta < 0 else "same"),
                    "delta_amount": delta,
                    "delta_percent": pct,
                    "current_price": cur,
                    "previous_price": prev,
                    "last_changed_at": current.get("observed_at"),
                }
            except Exception:
                pass

        if item.get("review_summary"):
            item["review_confidence_summary"] = build_review_confidence_summary(item.get("review_summary"))
        if item.get("confidence_summary") or item.get("review_summary") or item.get("availability_summary"):
            item["pros_watchouts"] = build_pros_watchouts(
                item.get("confidence_summary"),
                item.get("review_summary"),
                item.get("availability_summary"),
            )

        # Card-level size recommendation by brand/product chart when user measurements are available.
        if latest_user_measurements:
            pm_rows = product_measurement_map.get(pid) or []
            fit_preference = _fit_preference_for_category(latest_fit_profile, item.get("category"))
            size_chart = _recommend_size_from_measurement_rows(
                pm_rows,
                latest_user_measurements,
                item.get("category"),
                source_label="Brand chart / product measurements",
                fit_preference=fit_preference,
            )
            if not size_chart:
                brand = str((p.get("brand") or item.get("brand") or "")).strip().lower()
                category = str((p.get("category_override") or p.get("category") or item.get("category") or "")).strip().lower()
                gender = str((p.get("gender_override") or p.get("gender") or item.get("gender") or "")).strip().lower()
                for truth in measurements_truth_rows:
                    if str(truth.get("brand") or "").strip().lower() != brand:
                        continue
                    truth_cat = str(truth.get("category") or "").strip().lower()
                    product_cat_family = _category_family_for_sizing(category)
                    
                    if truth_cat and truth_cat != product_cat_family and truth_cat != category:
                        continue
                        
                    truth_gender = str(truth.get("gender") or "").strip().lower()
                    if gender in {"male", "female"} and truth_gender not in {gender, "unisex"}:
                        continue
                    size_data = truth.get("size_data") if isinstance(truth.get("size_data"), dict) else {}
                    rows = [{"size": s, "measurements": m} for s, m in size_data.items()] if isinstance(size_data, dict) else []
                    size_chart = _recommend_size_from_measurement_rows(
                        rows,
                        latest_user_measurements,
                        category,  # pass original category so anchors work properly
                        source_label="Brand size chart",
                        fit_preference=fit_preference,
                    )
                    if size_chart:
                        size_chart["chart_metadata"] = {
                            "region": truth.get("region") or "US",
                            "chart_confidence": truth.get("confidence_score"),
                            "verified_at": truth.get("verified_at"),
                        }
                        break
            if size_chart:
                if item.get("size_recommendation") and not item.get("profile_size_recommendation"):
                    item["profile_size_recommendation"] = item.get("size_recommendation")
                item["size_recommendation"] = size_chart
                item["size_recommendation_by_brand_chart"] = size_chart
                item["sizing_confidence_source_label"] = size_chart.get("sizing_confidence_source")

    return items
