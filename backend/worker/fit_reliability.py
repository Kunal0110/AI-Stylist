"""
Landmark reliability and geometry helpers for fit intelligence.
"""

from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from typing import Any, Optional


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(v)))


def _safe_float(v: Any) -> float | None:
    try:
        f = float(v)
    except Exception:
        return None
    if not math.isfinite(f):
        return None
    return f


def _parse_bbox(bbox: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    vals = [_safe_float(v) for v in bbox]
    if any(v is None for v in vals):
        return None
    x1, y1, x2, y2 = vals  # type: ignore[misc]
    if x2 <= x1 or y2 <= y1:
        return None
    return float(x1), float(y1), float(x2), float(y2)


def _iter_named_points(keypoints: dict[str, Any] | None) -> list[tuple[str, float, float, float]]:
    if not isinstance(keypoints, dict):
        return []
    out: list[tuple[str, float, float, float]] = []
    for name, p in keypoints.items():
        if not isinstance(name, str):
            continue
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x = _safe_float(p[0])
        y = _safe_float(p[1])
        c = _safe_float(p[2]) if len(p) > 2 else 1.0
        if x is None or y is None:
            continue
        out.append((name, x, y, 1.0 if c is None else _clamp(c)))
    return out


def _bbox_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    denom = area_a + area_b - inter
    return 0.0 if denom <= 0 else _clamp(inter / denom)


@lru_cache(maxsize=1)
def _load_calibration_bins() -> list[dict[str, float]]:
    """
    Optional reliability calibration learned from DeepFashion2 evaluation.

    Calibration is ignored when marked as not runtime-safe unless
    FIT_RELIABILITY_FORCE_CALIBRATION=true is set.
    """
    env_path = (os.getenv("FIT_RELIABILITY_CALIBRATION_PATH") or "").strip()
    default_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "deepfashion2_reliability_calibration.json")
    path = env_path or default_path
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        force = (os.getenv("FIT_RELIABILITY_FORCE_CALIBRATION") or "false").strip().lower() == "true"
        allow_runtime = bool(payload.get("allow_runtime", True)) if isinstance(payload, dict) else True
        if not allow_runtime and not force:
            return []

        bins = payload.get("bins") if isinstance(payload, dict) else None
        if not isinstance(bins, list):
            return []
        out: list[dict[str, float]] = []
        for row in bins:
            if not isinstance(row, dict):
                continue
            start = _clamp(float(row.get("start", 0.0)))
            end = _clamp(float(row.get("end", 0.0)))
            success = _clamp(float(row.get("success_rate_iou_0_5", row.get("success", 0.0))))
            count = float(row.get("count", 0.0))
            if end <= start or count < 8:
                continue
            out.append({"start": start, "end": end, "success": success})
        return out
    except Exception:
        return []


def _apply_calibration(raw_score: float) -> float:
    bins = _load_calibration_bins()
    if not bins:
        return _clamp(raw_score)
    s = _clamp(raw_score)
    for b in bins:
        lo = float(b["start"])
        hi = float(b["end"])
        if lo <= s < hi or (hi >= 1.0 and s <= hi):
            # Keep deterministic signal dominant but ground with empirical pass rate.
            return _clamp((s * 0.65) + (float(b["success"]) * 0.35))
    return s


def _bbox_iou_proxy(keypoints: dict[str, Any] | None, bbox: Any) -> float:
    pts = _iter_named_points(keypoints)
    bb = _parse_bbox(bbox)
    if not pts or bb is None:
        return 0.5

    xs = [p[1] for p in pts]
    ys = [p[2] for p in pts]
    kp_box = (min(xs), min(ys), max(xs), max(ys))
    if kp_box[2] <= kp_box[0] or kp_box[3] <= kp_box[1]:
        return 0.35

    iou = _bbox_iou(kp_box, bb)
    bx1, by1, bx2, by2 = bb
    bw = max(1.0, bx2 - bx1)
    bh = max(1.0, by2 - by1)

    inside = 0
    for _, x, y, _ in pts:
        if bx1 <= x <= bx2 and by1 <= y <= by2:
            inside += 1
    inside_frac = inside / max(1, len(pts))

    occ = ((kp_box[2] - kp_box[0]) * (kp_box[3] - kp_box[1])) / (bw * bh)
    # Ideal is not tiny and not almost full box. Triangular score around ~0.45 occupancy.
    occ_score = 1.0 - min(1.0, abs(occ - 0.45) / 0.45)
    return _clamp((iou * 0.5) + (inside_frac * 0.3) + (occ_score * 0.2))


def _spread_and_consistency_proxy(keypoints: dict[str, Any] | None, bbox: Any) -> float:
    pts = _iter_named_points(keypoints)
    if not pts:
        return 0.35

    bb = _parse_bbox(bbox)
    if bb is None:
        xs = [p[1] for p in pts]
        ys = [p[2] for p in pts]
        bb = (min(xs), min(ys), max(xs), max(ys))
    bx1, by1, bx2, by2 = bb
    bw = max(1.0, bx2 - bx1)
    bh = max(1.0, by2 - by1)

    pt_map = {n: (x, y, c) for n, x, y, c in pts}

    def pair_lr_score(left_name: str, right_name: str) -> tuple[float, float | None]:
        l = pt_map.get(left_name)
        r = pt_map.get(right_name)
        if not l or not r:
            return 0.5, None
        width = (r[0] - l[0]) / bw
        if width <= 0:
            return 0.0, None
        # penalize impossible/extreme widths but don't overfit style silhouette
        width_score = 1.0 - min(1.0, max(0.0, width - 1.15) / 0.6)
        return _clamp(width_score), width

    waist_pair_score, waist_w = pair_lr_score("waist_left", "waist_right")
    hip_pair_score, hip_w = pair_lr_score("hip_left", "hip_right")
    hem_pair_score, hem_w = pair_lr_score("hem_left", "hem_right")

    # Vertical ordering consistency for pants landmarks.
    y_vals = {}
    for group in ("waist", "hip", "hem"):
        p1 = pt_map.get(f"{group}_left")
        p2 = pt_map.get(f"{group}_right")
        if p1 and p2:
            y_vals[group] = (p1[1] + p2[1]) / 2.0
        elif p1:
            y_vals[group] = p1[1]
        elif p2:
            y_vals[group] = p2[1]
    order_score = 0.5
    separation_score = 0.5
    if {"waist", "hip", "hem"}.issubset(y_vals):
        ok_order = y_vals["waist"] < y_vals["hip"] < y_vals["hem"]
        order_score = 1.0 if ok_order else 0.1
        d1 = (y_vals["hip"] - y_vals["waist"]) / bh
        d2 = (y_vals["hem"] - y_vals["hip"]) / bh
        # Encourage meaningful vertical separation and avoid collapse.
        d1s = _clamp((d1 - 0.03) / 0.25)
        d2s = _clamp((d2 - 0.06) / 0.5)
        separation_score = (d1s + d2s) / 2.0

    # Width progression plausibility: hip often >= waist; hem can vary but not explode.
    progression_score = 0.5
    if waist_w is not None and hip_w is not None:
        ratio = hip_w / max(waist_w, 1e-6)
        progression_score = 1.0 - min(1.0, abs(ratio - 1.05) / 0.9)
    if hip_w is not None and hem_w is not None:
        hem_ratio = hem_w / max(hip_w, 1e-6)
        progression_score = (progression_score * 0.6) + ((1.0 - min(1.0, abs(hem_ratio - 0.85) / 1.0)) * 0.4)

    xs = [p[1] for p in pts]
    ys = [p[2] for p in pts]
    spread_x = (max(xs) - min(xs)) / bw if len(xs) >= 2 else 0.0
    spread_y = (max(ys) - min(ys)) / bh if len(ys) >= 2 else 0.0
    spread_score = _clamp((spread_x * 0.45) + (spread_y * 0.75), 0.0, 1.0)

    confs = [p[3] for p in pts if p[3] is not None]
    conf_consistency = 0.5
    if confs:
        avg = sum(confs) / len(confs)
        var = sum((c - avg) ** 2 for c in confs) / len(confs)
        # Moderate variance is okay; extreme variance likely unstable landmarks.
        conf_consistency = _clamp(1.0 - (var / 0.18))

    lr_mean = (waist_pair_score + hip_pair_score + hem_pair_score) / 3.0
    return _clamp(
        (lr_mean * 0.22)
        + (order_score * 0.22)
        + (separation_score * 0.18)
        + (progression_score * 0.18)
        + (spread_score * 0.12)
        + (conf_consistency * 0.08)
    )


def _critical_pair_coverage(keypoints: dict[str, Any] | None) -> float:
    pts = {n for n, *_ in _iter_named_points(keypoints)}
    pairs = [
        ("waist_left", "waist_right"),
        ("hip_left", "hip_right"),
        ("hem_left", "hem_right"),
    ]
    pair_hits = sum(1 for a, b in pairs if a in pts and b in pts)
    return _clamp(pair_hits / len(pairs))


def compute_raw_landmark_reliability(
    keypoints: dict[str, Any] | None,
    *,
    expected_points: int,
    avg_confidence: float,
    anchor_measurement: Optional[float] = None,
    bbox: Any = None,
) -> float:
    """
    Deterministic raw reliability score in [0,1], before empirical calibration.

    Signals:
    - keypoint coverage
    - model keypoint confidence
    - bbox/landmark overlap proxy (IoU-like without ground truth)
    - keypoint spread and pants landmark consistency
    - optional anchor measurement prior
    """
    kp_count = len(_iter_named_points(keypoints))
    coverage = (kp_count / max(1, expected_points)) if expected_points > 0 else 0.0
    coverage = _clamp(coverage)
    critical_coverage = _critical_pair_coverage(keypoints)
    conf = _clamp(avg_confidence)
    bbox_proxy = _bbox_iou_proxy(keypoints, bbox)
    consistency = _spread_and_consistency_proxy(keypoints, bbox)
    anchor_bonus = 0.05 if (anchor_measurement and anchor_measurement > 0) else 0.0

    joint = _clamp(bbox_proxy * consistency)
    conf_gated = _clamp(conf * ((bbox_proxy + consistency) / 2.0))
    score = (
        (conf_gated * 0.02)
        + (coverage * 0.06)
        + (critical_coverage * 0.10)
        + (bbox_proxy * 0.28)
        + (consistency * 0.22)
        + (joint * 0.32)
        + anchor_bonus
    )
    return _clamp(score)


def compute_landmark_reliability(
    keypoints: dict[str, Any] | None,
    *,
    expected_points: int,
    avg_confidence: float,
    anchor_measurement: Optional[float] = None,
    bbox: Any = None,
) -> float:
    """
    Calibrated reliability score in [0,1].
    """
    raw = compute_raw_landmark_reliability(
        keypoints,
        expected_points=expected_points,
        avg_confidence=avg_confidence,
        anchor_measurement=anchor_measurement,
        bbox=bbox,
    )
    return _apply_calibration(raw)


def extract_pants_geometry(landmarks: dict[str, Any] | None) -> dict[str, float]:
    """
    Build simple normalized geometry features from pants landmarks.
    """
    if not isinstance(landmarks, dict):
        return {}

    keypoints = landmarks.get("keypoints") or {}
    if not isinstance(keypoints, dict):
        return {}

    def xy(name: str) -> tuple[float, float] | None:
        p = keypoints.get(name)
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            return None
        try:
            x = float(p[0])
            y = float(p[1])
            if not (math.isfinite(x) and math.isfinite(y)):
                return None
            return x, y
        except Exception:
            return None

    wl = xy("waist_left")
    wr = xy("waist_right")
    hl = xy("hip_left")
    hr = xy("hip_right")
    hem_l = xy("hem_left")
    hem_r = xy("hem_right")

    geom: dict[str, float] = {}
    if wl and wr and wr[0] > wl[0]:
        geom["waist_width_px"] = abs(wr[0] - wl[0])
    if hl and hr and hr[0] > hl[0]:
        geom["hip_width_px"] = abs(hr[0] - hl[0])
    if hem_l and hem_r and hem_r[0] > hem_l[0]:
        geom["hem_width_px"] = abs(hem_r[0] - hem_l[0])

    bbox = landmarks.get("bbox")
    if isinstance(bbox, list) and len(bbox) == 4:
        try:
            w = max(1.0, float(bbox[2] - bbox[0]))
            h = max(1.0, float(bbox[3] - bbox[1]))
            geom["bbox_w_px"] = w
            geom["bbox_h_px"] = h
            geom["aspect_ratio"] = h / w
        except Exception:
            pass

    # Normalize widths if bbox width exists.
    bw = geom.get("bbox_w_px")
    if bw and bw > 0:
        for k in ("waist_width_px", "hip_width_px", "hem_width_px"):
            if k in geom:
                geom[k.replace("_px", "_norm")] = geom[k] / bw
    return geom


def geometry_similarity(user_landmarks: dict[str, Any] | None, product_landmarks: dict[str, Any] | None) -> float:
    """
    Compare normalized garment geometry in [0,1].
    """
    ug = extract_pants_geometry(user_landmarks)
    pg = extract_pants_geometry(product_landmarks)
    dims = ["waist_width_norm", "hip_width_norm", "hem_width_norm", "aspect_ratio"]
    diffs = []
    for d in dims:
        if d in ug and d in pg:
            ud = float(ug[d])
            pd = float(pg[d])
            if not (math.isfinite(ud) and math.isfinite(pd)):
                continue
            diffs.append(abs(ud - pd))
    if not diffs:
        return 0.5
    mae = sum(diffs) / len(diffs)
    # Lower diff is better. Keep score in [0.2, 1.0].
    return _clamp(1.0 - (mae * 1.6), 0.2, 1.0)
