"""
Lightweight visual profile extraction for uploaded wardrobe garments.

Deterministic heuristics (fast, local):
- color palette + primary color family
- pattern type (solid / striped / graphic / patterned)
- silhouette/fit vibe (slim / regular / relaxed / oversized)
- style cues (casual / streetwear / office / active / formal)
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from PIL import Image


_COLOR_SWATCHES = [
    ("black", (20, 20, 20)),
    ("white", (235, 235, 235)),
    ("grey", (140, 140, 140)),
    ("navy", (35, 55, 110)),
    ("blue", (55, 110, 190)),
    ("green", (70, 145, 80)),
    ("olive", (112, 120, 62)),
    ("red", (180, 60, 60)),
    ("pink", (220, 150, 175)),
    ("brown", (120, 85, 60)),
    ("beige", (210, 190, 150)),
    ("cream", (235, 225, 200)),
    ("yellow", (220, 190, 70)),
    ("orange", (220, 140, 60)),
    ("purple", (130, 90, 170)),
]


def _nearest_color_name(rgb: tuple[float, float, float]) -> str:
    r, g, b = rgb
    best_name = "grey"
    best_dist = 10**9
    for name, sw in _COLOR_SWATCHES:
        d = (r - sw[0]) ** 2 + (g - sw[1]) ** 2 + (b - sw[2]) ** 2
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name


def _dominant_palette(arr: np.ndarray, k: int = 3) -> list[str]:
    # Quantize quickly by binning instead of clustering.
    flat = arr.reshape(-1, 3).astype(np.float32)
    if flat.size == 0:
        return []
    bins = np.clip((flat // 32).astype(np.int16), 0, 7)
    keys = (bins[:, 0] * 64 + bins[:, 1] * 8 + bins[:, 2]).astype(np.int32)
    uniq, counts = np.unique(keys, return_counts=True)
    order = np.argsort(-counts)
    out: list[str] = []
    for idx in order[: min(k, len(order))]:
        key = int(uniq[idx])
        rbin = key // 64
        gbin = (key % 64) // 8
        bbin = key % 8
        rgb = (rbin * 32 + 16, gbin * 32 + 16, bbin * 32 + 16)
        name = _nearest_color_name(rgb)
        if name not in out:
            out.append(name)
    return out


def _pattern_type(arr: np.ndarray) -> str:
    if arr.size == 0:
        return "unknown"
    gray = arr.mean(axis=2).astype(np.float32) / 255.0
    gx = np.abs(np.diff(gray, axis=1)).mean() if gray.shape[1] > 1 else 0.0
    gy = np.abs(np.diff(gray, axis=0)).mean() if gray.shape[0] > 1 else 0.0
    edge_density = float((gx + gy) / 2.0)

    # Color diversity proxy
    flat = arr.reshape(-1, 3)
    bins = np.clip((flat // 32).astype(np.int16), 0, 7)
    keys = bins[:, 0] * 64 + bins[:, 1] * 8 + bins[:, 2]
    diversity = float(len(np.unique(keys))) / 512.0

    stripe_bias = max(gx, gy) / (min(gx, gy) + 1e-6) if (gx > 0 or gy > 0) else 1.0
    if edge_density < 0.035 and diversity < 0.06:
        return "solid"
    if stripe_bias > 1.9 and edge_density > 0.045:
        return "striped"
    if diversity > 0.18 and edge_density > 0.055:
        return "graphic"
    return "patterned"


def _fit_vibe(landmarks: Optional[dict[str, Any]], category: str, img_w: int, img_h: int) -> str:
    bbox = (landmarks or {}).get("bbox") if isinstance(landmarks, dict) else None
    if not (isinstance(bbox, list) and len(bbox) == 4):
        return "regular"
    bw = max(1.0, float(bbox[2] - bbox[0]))
    bh = max(1.0, float(bbox[3] - bbox[1]))
    ratio = bw / bh
    coverage = (bw * bh) / max(1.0, float(img_w * img_h))
    c = (category or "").lower()

    if c in {"tshirts", "shirts", "polos", "sweaters", "hoodies", "jackets", "coats", "blazers", "tops", "outerwear"}:
        if ratio > 0.9 or coverage > 0.58:
            return "oversized"
        if ratio > 0.72 or coverage > 0.44:
            return "relaxed"
        if ratio < 0.46 and coverage < 0.24:
            return "slim"
        return "regular"
    if c in {"pants", "jeans", "trousers", "bottoms", "shorts"}:
        if ratio > 0.58:
            return "relaxed"
        if ratio < 0.32:
            return "slim"
        return "regular"
    return "regular"


def _style_cues(category: str, pattern: str, palette: list[str], fit_vibe: str) -> list[str]:
    c = (category or "").lower()
    cues: list[str] = []
    neutrals = {"black", "white", "grey", "navy", "beige", "cream", "brown", "olive"}
    palette_set = set(palette)

    if c in {"activewear"}:
        cues.extend(["active", "athleisure"])
    if c in {"shirts", "blazers", "coats", "suits"} and pattern in {"solid", "striped"}:
        cues.append("office")
    if pattern == "graphic":
        cues.extend(["streetwear", "casual"])
    if pattern == "solid":
        cues.append("minimal")
    if fit_vibe in {"oversized", "relaxed"}:
        cues.append("casual")
    if fit_vibe == "slim" and c in {"shirts", "pants", "blazers", "suits"}:
        cues.append("tailored")
    if palette_set and palette_set.issubset(neutrals):
        cues.append("versatile")

    out: list[str] = []
    for cue in cues:
        if cue not in out:
            out.append(cue)
    return out[:6]


def extract_vision_style_strategy(image: Image.Image, category: str) -> dict[str, Any]:
    prompt = (
        f"You are an elite personal fashion stylist analyzing a user's uploaded {category or 'garment'}.\n"
        "Return ONLY a strictly valid JSON object.\n"
        "Required top-level keys:\n"
        "1) 'category': One of exactly [tshirts, shirts, pants, jeans, dresses, skirts, shorts, sweaters, jackets, coats, suits, activewear, swimwear, intimates, shoes, accessories]\n"
        "2) 'garment_breakdown': A concrete physical description of the garment in the image. Mention actual color, pattern, silhouette, and aesthetic vibe.\n"
        "3) 'matching_strategy': Clear outfit-building instructions for how to pair this garment.\n"
        "4) 'source_descriptor': A short noun phrase describing the item, like 'black ash striped t-shirt' or 'olive relaxed cargo pant'. Never use placeholders.\n"
        "5) 'dominant_colors': An array of 1-5 concrete color names visible in the garment.\n"
        "6) 'pattern_summary': A short pattern summary such as 'solid', 'striped', 'graphic', or 'patterned'.\n"
        "7) 'silhouette_summary': A short silhouette summary such as 'slim', 'regular', 'relaxed', or 'oversized'.\n"
        "8) 'occasion_fit': An array of likely use cases like ['casual','office_casual'].\n"
        "9) 'style_direction': An array of style words like ['clean','modern','minimal'].\n"
        "10) 'structured_strategy': An object with these keys:\n"
        "   - preferred_target_categories: array of categories\n"
        "   - preferred_color_families: array of colors\n"
        "   - avoid_color_families: array of colors to avoid\n"
        "   - preferred_pattern_balance: short rule\n"
        "   - preferred_fit_balance: short rule\n"
        "   - occasion_modes: array\n"
        "   - style_direction: array\n"
        "   - fabric_preferences: array\n"
        "   - avoid_rules: array of outfit rules to avoid\n"
        "Rules:\n"
        "- Use only valid JSON.\n"
        "- Never use words like 'unknown', 'neutral/standard', or placeholders.\n"
        "- The strategy must be operational and prescriptive, not generic editorial prose.\n"
        "- Base all outputs on the garment actually shown in the image.\n"
    )
    try:
        import os
        import json
        import logging
        import google.generativeai as genai
        
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            return {}
            
        genai.configure(api_key=api_key)
        
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content(
            [prompt, image],
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
                temperature=0.2,
            )
        )
        
        text = (response.text or "").strip()
        if "```" in text:
            text = text.replace("```json", "").replace("```", "").strip()
            
        parsed = json.loads(text) if text else {}
        parsed = _normalize_vision_strategy(parsed, category)
        logging.getLogger(__name__).info(f"\n{'='*40}\n✨ VISION LLM STRATEGY GENERATED ✨\n{'='*40}\n{json.dumps(parsed, indent=2)}\n{'='*40}\n")
        return parsed
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Vision Style Strategy failed: {e}")
        try:
            import base64
            import io
            import json
            from openai import OpenAI

            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                return {}

            buf = io.BytesIO()
            image.save(buf, format="PNG")
            data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
            client = OpenAI(api_key=api_key)
            chat = client.chat.completions.create(
                model=os.getenv("VISION_STYLE_FALLBACK_MODEL", "gpt-4o-mini"),
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    }
                ],
                temperature=0.1,
                max_tokens=1200,
            )
            text = (chat.choices[0].message.content or "") if chat.choices else ""
            if "```" in text:
                text = text.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(text) if text else {}
            return _normalize_vision_strategy(parsed, category)
        except Exception as fallback_error:
            logging.getLogger(__name__).error(f"Vision Style Strategy OpenAI fallback failed: {fallback_error}")
            return {}


def _normalize_vision_strategy(parsed: dict[str, Any], category: str) -> dict[str, Any]:
    allowed_categories = {
        "tshirts", "shirts", "pants", "jeans", "dresses", "skirts", "shorts",
        "sweaters", "jackets", "coats", "suits", "activewear", "swimwear",
        "intimates", "shoes", "accessories",
    }
    out = dict(parsed or {}) if isinstance(parsed, dict) else {}
    cat = str(out.get("category") or category or "garment").strip().lower()
    out["category"] = cat if cat in allowed_categories else str(category or "garment").strip().lower()

    garment_breakdown = str(out.get("garment_breakdown") or "").strip()
    matching_strategy = str(out.get("matching_strategy") or "").strip()
    source_descriptor = str(out.get("source_descriptor") or "").strip()
    if not source_descriptor:
        source_descriptor = f"{out['category']}".replace("_", " ")
    out["garment_breakdown"] = garment_breakdown
    out["matching_strategy"] = matching_strategy
    out["source_descriptor"] = source_descriptor

    def _clean_list(value: Any, fallback: list[str] | None = None, limit: int = 8) -> list[str]:
        items = value if isinstance(value, list) else fallback or []
        out_items: list[str] = []
        for item in items:
            s = str(item).strip().lower()
            if s and s not in {"unknown", "neutral/standard", "n/a", "none"} and s not in out_items:
                out_items.append(s)
        return out_items[:limit]

    dominant_colors = _clean_list(out.get("dominant_colors"))
    style_direction = _clean_list(out.get("style_direction"))
    occasion_fit = _clean_list(out.get("occasion_fit"))
    out["dominant_colors"] = dominant_colors
    out["style_direction"] = style_direction
    out["occasion_fit"] = occasion_fit
    out["pattern_summary"] = str(out.get("pattern_summary") or "").strip().lower()
    out["silhouette_summary"] = str(out.get("silhouette_summary") or "").strip().lower()

    ss = out.get("structured_strategy")
    if not isinstance(ss, dict):
        ss = {}
    normalized_ss = {
        "preferred_target_categories": _clean_list(ss.get("preferred_target_categories")),
        "preferred_color_families": _clean_list(ss.get("preferred_color_families"), dominant_colors),
        "avoid_color_families": _clean_list(ss.get("avoid_color_families")),
        "preferred_pattern_balance": str(ss.get("preferred_pattern_balance") or "").strip().lower(),
        "preferred_fit_balance": str(ss.get("preferred_fit_balance") or "").strip().lower(),
        "occasion_modes": _clean_list(ss.get("occasion_modes"), occasion_fit),
        "style_direction": _clean_list(ss.get("style_direction"), style_direction),
        "fabric_preferences": _clean_list(ss.get("fabric_preferences")),
        "avoid_rules": _clean_list(ss.get("avoid_rules")),
    }
    out["structured_strategy"] = normalized_ss
    return out


def extract_wardrobe_visual_profile(
    image: Image.Image,
    *,
    category: Optional[str] = None,
    landmarks: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    rgb = image.convert("RGB")
    small = rgb.resize((96, 96))
    arr = np.array(small, dtype=np.uint8)

    palette = _dominant_palette(arr, k=3)
    primary_color = palette[0] if palette else None
    pattern = _pattern_type(arr)
    fit_vibe = _fit_vibe(landmarks, category or "", rgb.size[0], rgb.size[1])
    style_cues = _style_cues(category or "", pattern, palette, fit_vibe)

    vision_analysis = {}
    try:
        vision_analysis = extract_vision_style_strategy(rgb, category or "garment")
    except Exception:
        pass

    return {
        "primary_color": primary_color,
        "color_palette": palette,
        "pattern": pattern,
        "fit_vibe": fit_vibe,
        "style_cues": style_cues,
        "vision_analysis": vision_analysis,
        "analyzer": "wardrobe_visual_profile_v2_vision",
    }
