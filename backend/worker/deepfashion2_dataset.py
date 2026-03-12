"""
Helpers for reading DeepFashion2 annotations and deriving geometry ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any, Iterable, Optional

import numpy as np
from PIL import Image, ImageDraw


# DeepFashion2 category ids.
_DEEPFASHION2_CATEGORY_MAP: dict[int, str] = {
    1: "tshirts",         # short sleeve top
    2: "shirts",          # long sleeve top
    3: "jackets",         # short sleeve outwear
    4: "coats",           # long sleeve outwear
    5: "vests",           # vest
    6: "tops",            # sling
    7: "shorts",          # shorts
    8: "pants",           # trousers
    9: "skirts",          # skirt
    10: "dresses",        # short sleeve dress
    11: "dresses",        # long sleeve dress
    12: "dresses",        # vest dress
    13: "dresses",        # sling dress
}


@dataclass
class DeepFashion2Item:
    image_path: str
    annotation_path: str
    item_key: str
    category_id: int
    category_name: str
    canonical_category: str
    bbox: list[float]
    segmentation: list[list[float]]


def canonical_from_category_id(category_id: int) -> str:
    return _DEEPFASHION2_CATEGORY_MAP.get(int(category_id), "apparel")


def _resolve_split_dirs(dataset_root: str | Path, split: str) -> tuple[Path, Path]:
    root = Path(dataset_root)
    split_norm = (split or "validation").strip().lower()
    split_aliases = {
        "validation": ["validation", "valid", "val"],
        "valid": ["valid", "validation", "val"],
        "val": ["val", "validation", "valid"],
        "train": ["train", "training"],
    }
    split_names = split_aliases.get(split_norm, [split_norm])

    # Helpful guard for a common dataset mix-up.
    train_csv = root / "train.csv"
    if train_csv.exists():
        try:
            head = train_csv.read_text().splitlines()[0].strip().lower()
            if "frontal/lateral" in head and "cardiomegaly" in head:
                raise ValueError(
                    "Dataset under this folder appears to be CheXpert (chest X-ray), "
                    "not DeepFashion2. Please point to the real DeepFashion2 root."
                )
        except ValueError:
            raise
        except Exception:
            pass

    candidates = []
    for split_name in split_names:
        candidates.extend(
            [
                (root / split_name / "image", root / split_name / "annos"),
                (root / split_name / "images", root / split_name / "annos"),
                (root / split_name / "image", root / split_name / "annotations"),
                (root / split_name / "images", root / split_name / "annotations"),
            ]
        )
    candidates.extend(
        [
            (root / "image", root / "annos"),
            (root / "images", root / "annos"),
            (root / "image", root / "annotations"),
            (root / "images", root / "annotations"),
        ]
    )

    for image_dir, anno_dir in candidates:
        if image_dir.exists() and anno_dir.exists():
            return image_dir, anno_dir

    raise FileNotFoundError(
        f"Unable to find DeepFashion2 directories under {root}. "
        "Expected split/image + split/annos style layout."
    )


def _as_bbox(value: Any) -> Optional[list[float]]:
    if not isinstance(value, (list, tuple)):
        return None
    if len(value) != 4:
        return None
    try:
        x1, y1, x2, y2 = [float(v) for v in value]
        if x2 <= x1 or y2 <= y1:
            return None
        return [x1, y1, x2, y2]
    except Exception:
        return None


def _as_polygons(value: Any) -> list[list[float]]:
    if not isinstance(value, list):
        return []

    polygons: list[list[float]] = []
    for poly in value:
        if isinstance(poly, list) and len(poly) >= 6:
            try:
                coords = [float(v) for v in poly]
            except Exception:
                continue
            if len(coords) % 2 == 0:
                polygons.append(coords)
    return polygons


def _find_image_path(image_dir: Path, anno_path: Path) -> Optional[Path]:
    stem = anno_path.stem
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        p = image_dir / f"{stem}{ext}"
        if p.exists():
            return p
    return None


def iter_deepfashion2_items(
    dataset_root: str | Path,
    *,
    split: str = "validation",
    include_categories: Optional[set[str]] = None,
    limit: Optional[int] = None,
) -> Iterable[DeepFashion2Item]:
    """
    Iterate DeepFashion2 per-image annotations.
    """
    image_dir, anno_dir = _resolve_split_dirs(dataset_root, split)

    yielded = 0
    for anno_path in sorted(anno_dir.glob("*.json")):
        try:
            payload = json.loads(anno_path.read_text())
        except Exception:
            continue

        image_path = _find_image_path(image_dir, anno_path)
        if image_path is None:
            continue

        for key, item in payload.items():
            if not (isinstance(key, str) and key.startswith("item")):
                continue
            if not isinstance(item, dict):
                continue

            category_id = int(item.get("category_id") or 0)
            canonical = canonical_from_category_id(category_id)
            if include_categories and canonical not in include_categories:
                continue

            bbox = _as_bbox(item.get("bounding_box") or item.get("bbox"))
            if bbox is None:
                continue

            segmentation = _as_polygons(item.get("segmentation"))
            category_name = str(item.get("category_name") or "")

            yield DeepFashion2Item(
                image_path=str(image_path),
                annotation_path=str(anno_path),
                item_key=key,
                category_id=category_id,
                category_name=category_name,
                canonical_category=canonical,
                bbox=bbox,
                segmentation=segmentation,
            )
            yielded += 1
            if limit and yielded >= limit:
                return


def bbox_iou(a: list[float], b: list[float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b

    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)

    inter_w = max(0.0, inter_x2 - inter_x1)
    inter_h = max(0.0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h

    area_a = max(0.0, (ax2 - ax1)) * max(0.0, (ay2 - ay1))
    area_b = max(0.0, (bx2 - bx1)) * max(0.0, (by2 - by1))
    union = area_a + area_b - inter_area
    if union <= 0:
        return 0.0
    return float(inter_area / union)


def segmentation_width_norms(
    segmentation: list[list[float]],
    bbox: list[float],
    image_size: tuple[int, int],
    *,
    ratios: tuple[float, float, float] = (0.22, 0.45, 0.92),
) -> dict[str, float]:
    """
    Estimate normalized garment widths from segmentation at vertical bands.
    """
    x1, y1, x2, y2 = bbox
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)

    if not segmentation:
        return {}

    w, h = image_size
    mask_img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask_img)

    for poly in segmentation:
        if len(poly) < 6:
            continue
        points = [(float(poly[i]), float(poly[i + 1])) for i in range(0, len(poly), 2)]
        draw.polygon(points, outline=1, fill=1)

    mask = np.array(mask_img, dtype=np.uint8)

    out: dict[str, float] = {}
    names = ["waist_width_norm", "hip_width_norm", "hem_width_norm"]
    for name, r in zip(names, ratios):
        y = int(round(y1 + (bh * r)))
        y = max(0, min(h - 1, y))
        # Median across a small vertical band to reduce jagged polygon edge noise.
        widths: list[float] = []
        for yy in range(max(0, y - 2), min(h, y + 3)):
            row = mask[yy, :]
            xs = np.where(row > 0)[0]
            if xs.size < 2:
                continue
            widths.append(float(xs[-1] - xs[0]))
        if not widths:
            continue
        width = float(np.median(np.array(widths, dtype=np.float32)))
        if width <= 1.0:
            continue
        width_norm = float(width / bw)
        if not np.isfinite(width_norm):
            continue
        # Skip clearly invalid widths and clamp plausible extremes.
        if width_norm <= 0.02 or width_norm > 2.5:
            continue
        out[name] = float(np.clip(width_norm, 0.05, 1.25))
    return out
