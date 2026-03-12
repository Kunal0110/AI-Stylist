"""
Evaluate HRNet DeepFashion2 landmark quality and optional category accuracy.

Example:
  python3 evaluate_deepfashion2.py \
    --dataset-root ./data/deepfashion2 \
    --split validation \
    --categories pants,shorts \
    --limit 500 \
    --out ./data/eval/deepfashion2_eval.json \
    --calibration-out ./data/deepfashion2_reliability_calibration.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
from statistics import mean, median
from typing import Any

from PIL import Image
from dotenv import load_dotenv

from worker.deepfashion2_dataset import (
    bbox_iou,
    iter_deepfashion2_items,
    segmentation_width_norms,
)
from worker.fit_reliability import compute_raw_landmark_reliability, extract_pants_geometry
from worker.hrnet_landmark_service import HRNetDeepFashion2LandmarkService


def _pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2 or len(xs) != len(ys):
        return 0.0
    x_bar = mean(xs)
    y_bar = mean(ys)
    num = sum((x - x_bar) * (y - y_bar) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - x_bar) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - y_bar) ** 2 for y in ys))
    den = den_x * den_y
    if den <= 0:
        return 0.0
    return float(num / den)


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    arr = sorted(float(v) for v in values)
    if len(arr) == 1:
        return arr[0]
    q = max(0.0, min(1.0, float(q)))
    pos = (len(arr) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return arr[lo]
    frac = pos - lo
    return (arr[lo] * (1.0 - frac)) + (arr[hi] * frac)


def _pred_bbox(pred: dict[str, Any]) -> list[float] | None:
    bbox = pred.get("bbox") if isinstance(pred, dict) else None
    if not isinstance(bbox, list) or len(bbox) != 4:
        return None
    try:
        x1, y1, x2, y2 = [float(v) for v in bbox]
        if x2 <= x1 or y2 <= y1:
            return None
        return [x1, y1, x2, y2]
    except Exception:
        return None


def _sane_norm(v: Any, *, lo: float = 0.03, hi: float = 1.35) -> float | None:
    try:
        x = float(v)
    except Exception:
        return None
    if not math.isfinite(x):
        return None
    if x < lo or x > hi:
        return None
    return x


def _geometry_mae(gt_geom: dict[str, float], pred_geom: dict[str, float]) -> float | None:
    keys = ("waist_width_norm", "hip_width_norm", "hem_width_norm")
    diffs: list[float] = []
    for k in keys:
        if k in gt_geom and k in pred_geom:
            gv = _sane_norm(gt_geom[k])
            pv = _sane_norm(pred_geom[k])
            if gv is None or pv is None:
                continue
            diffs.append(abs(gv - pv))
    if not diffs:
        return None
    return float(sum(diffs) / len(diffs))


def _build_calibration_bins(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bins: list[dict[str, Any]] = []
    for i in range(10):
        lo = i / 10.0
        hi = (i + 1) / 10.0
        if i < 9:
            bucket = [r for r in rows if lo <= r["raw_reliability"] < hi and r["iou"] is not None]
        else:
            bucket = [r for r in rows if lo <= r["raw_reliability"] <= hi and r["iou"] is not None]

        if not bucket:
            continue

        success = [1.0 if float(r["iou"]) >= 0.5 else 0.0 for r in bucket]
        bins.append(
            {
                "start": round(lo, 2),
                "end": round(hi, 2),
                "count": len(bucket),
                "avg_iou": round(mean(float(r["iou"]) for r in bucket), 4),
                "success_rate_iou_0_5": round(mean(success), 4),
            }
        )
    return bins


def evaluate(
    dataset_root: str,
    *,
    split: str,
    categories: set[str] | None,
    limit: int,
    device: str,
) -> dict[str, Any]:
    os.environ.setdefault("DEEPFASHION2_HRNET_DEVICE", device)
    detector = HRNetDeepFashion2LandmarkService()

    rows: list[dict[str, Any]] = []
    geometry_outlier_skips = 0

    for idx, item in enumerate(
        iter_deepfashion2_items(
            dataset_root,
            split=split,
            include_categories=categories,
            limit=limit,
        ),
        start=1,
    ):
        try:
            image = Image.open(item.image_path).convert("RGB")
        except Exception:
            continue

        pred = detector.detect(image, category_hint=item.canonical_category)
        pred_bbox = _pred_bbox(pred)
        iou = bbox_iou(pred_bbox, item.bbox) if pred_bbox else None

        gt_geom = segmentation_width_norms(item.segmentation, item.bbox, image.size)
        pred_geom = extract_pants_geometry(pred)
        geom_mae = _geometry_mae(gt_geom, pred_geom)

        avg_conf = float(pred.get("avg_confidence") or 0.0)
        expected_points = 6 if item.canonical_category in {"pants", "jeans", "shorts"} else 4
        raw_rel = compute_raw_landmark_reliability(
            pred.get("keypoints") if isinstance(pred, dict) else None,
            expected_points=expected_points,
            avg_confidence=avg_conf,
            anchor_measurement=None,
            bbox=pred.get("bbox") if isinstance(pred, dict) else None,
        )
        if gt_geom and pred_geom and geom_mae is None:
            geometry_outlier_skips += 1

        rows.append(
            {
                "image_path": item.image_path,
                "annotation_path": item.annotation_path,
                "item_key": item.item_key,
                "category": item.canonical_category,
                "gt_bbox": item.bbox,
                "pred_bbox": pred_bbox,
                "iou": round(float(iou), 6) if iou is not None else None,
                "geom_mae": round(float(geom_mae), 6) if geom_mae is not None else None,
                "avg_confidence": round(avg_conf, 6),
                "raw_reliability": round(float(raw_rel), 6),
                "source": str(pred.get("source") or "unknown"),
                "has_segmentation": bool(item.segmentation),
            }
        )

        if idx % 50 == 0:
            print(f"Processed {idx} samples...")

    if not rows:
        raise RuntimeError("No evaluable DeepFashion2 rows found. Check dataset_root/split/categories.")

    ious = [float(r["iou"]) for r in rows if r["iou"] is not None]
    maes = [float(r["geom_mae"]) for r in rows if r["geom_mae"] is not None]
    confs = [float(r["avg_confidence"]) for r in rows if r["iou"] is not None]
    raw_scores = [float(r["raw_reliability"]) for r in rows if r["iou"] is not None]

    fallback_count = sum(1 for r in rows if str(r["source"]).startswith("heuristic_fallback"))
    fallback_rate = round(fallback_count / max(1, len(rows)), 4)
    calibration_bins = _build_calibration_bins(rows)
    model_conf_iou_corr = round(_pearson(confs, ious), 4) if ious else None
    raw_rel_iou_corr = round(_pearson(raw_scores, ious), 4) if ious else None
    # Runtime-safe only when detector is active and raw confidence shows at least non-negative signal.
    allow_runtime = bool(
        fallback_rate <= 0.5
        and len(calibration_bins) >= 3
        and (raw_rel_iou_corr is not None and raw_rel_iou_corr >= 0.0)
    )

    report: dict[str, Any] = {
        "dataset_root": dataset_root,
        "split": split,
        "categories": sorted(categories) if categories else None,
        "samples": len(rows),
        "fallback_rate": fallback_rate,
        "allow_runtime_calibration": allow_runtime,
        "metrics": {
            "iou_mean": round(mean(ious), 4) if ious else None,
            "iou_median": round(median(ious), 4) if ious else None,
            "iou_p90": round(_percentile(ious, 0.9), 4) if ious else None,
            "iou_pass_rate_0_5": round(sum(1 for v in ious if v >= 0.5) / max(1, len(ious)), 4) if ious else None,
            "geometry_mae_mean": round(mean(maes), 4) if maes else None,
            "geometry_mae_p90": round(_percentile(maes, 0.9), 4) if maes else None,
            "geometry_rows_used": len(maes),
            "geometry_rows_skipped_outlier": int(geometry_outlier_skips),
            "confidence_iou_corr": model_conf_iou_corr,
            "raw_reliability_iou_corr": raw_rel_iou_corr,
        },
        "calibration": {
            "bins": calibration_bins,
        },
    }
    return report


def main() -> None:
    # Load repo-level and backend-level env files when invoked directly.
    backend_root = Path(__file__).resolve().parent
    load_dotenv(backend_root.parent / ".env", override=False)
    load_dotenv(backend_root / ".env", override=False)

    parser = argparse.ArgumentParser(description="Evaluate DeepFashion2 landmark + fit geometry quality.")
    parser.add_argument(
        "--dataset-root",
        default="./data/DeepFashion2/deepfashion2_original_images",
        help="DeepFashion2 dataset root.",
    )
    parser.add_argument("--split", default="validation", help="Dataset split: train/validation/valid/val.")
    parser.add_argument("--categories", default="pants,shorts", help="Comma-separated canonical categories.")
    parser.add_argument("--limit", type=int, default=500, help="Maximum number of items to evaluate.")
    parser.add_argument("--device", default="mps", help="HRNet inference device (mps/cpu/cuda).")
    parser.add_argument(
        "--require-hrnet",
        action="store_true",
        help="Fail if detector falls back too often (protects calibration quality).",
    )
    parser.add_argument("--out", default="./data/eval/deepfashion2_eval.json", help="Path to write eval report JSON.")
    parser.add_argument(
        "--calibration-out",
        default="./data/deepfashion2_reliability_calibration.json",
        help="Path to write reliability calibration JSON used by runtime.",
    )
    args = parser.parse_args()

    categories = {c.strip().lower() for c in args.categories.split(",") if c.strip()} if args.categories else None
    report = evaluate(
        args.dataset_root,
        split=args.split,
        categories=categories,
        limit=max(1, int(args.limit)),
        device=args.device,
    )
    if args.require_hrnet and float(report.get("fallback_rate", 1.0)) > 0.5:
        raise RuntimeError(
            "HRNet is not active for enough samples. Install/configure mmpose + checkpoint before calibration."
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2))
    print(f"Wrote evaluation report: {out_path}")

    calibration_payload = {
        "version": "deepfashion2_eval_v1",
        "source_report": str(out_path),
        "allow_runtime": bool(report.get("allow_runtime_calibration", False)),
        "fallback_rate": float(report.get("fallback_rate", 1.0)),
        "samples": int(report.get("samples", 0)),
        "bins": report.get("calibration", {}).get("bins", []),
    }
    calibration_out = Path(args.calibration_out)
    calibration_out.parent.mkdir(parents=True, exist_ok=True)
    calibration_out.write_text(json.dumps(calibration_payload, indent=2))
    print(f"Wrote reliability calibration: {calibration_out}")

    if float(report.get("fallback_rate", 0.0)) > 0.5:
        print(
            "WARNING: High fallback rate detected. Calibration file is marked allow_runtime=false. "
            "Configure HRNet to produce runtime-usable calibration."
        )

    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    main()
