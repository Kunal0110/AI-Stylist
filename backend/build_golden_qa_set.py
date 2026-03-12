#!/usr/bin/env python3
"""
Build a small golden QA review set (200-500 products) for manual validation.

Outputs a CSV + JSONL with model/heuristic suggestions for:
- gender
- category
- pattern
- fit vibe
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from supabase import Client, create_client

from worker.product_classifier import ProductClassifier

load_dotenv()


def get_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def _normalize_gender(g: str) -> str:
    s = (g or "").strip().lower()
    if s in {"men", "male", "man"}:
        return "male"
    if s in {"women", "female", "woman"}:
        return "female"
    if s in {"unisex", "unknown"}:
        return s
    return "unknown"


def _guess_pattern(text: str) -> tuple[str, float]:
    t = (text or "").lower()
    if any(x in t for x in ["graphic", "logo", "print"]):
        return "graphic", 0.85
    if any(x in t for x in ["striped", "stripe"]):
        return "striped", 0.85
    if any(x in t for x in ["plaid", "check", "pattern"]):
        return "patterned", 0.75
    if any(x in t for x in ["solid", "plain", "minimal"]):
        return "solid", 0.75
    return "unknown", 0.35


def _guess_fit_vibe(text: str) -> tuple[str, float]:
    t = (text or "").lower()
    if any(x in t for x in ["oversized", "boxy"]):
        return "oversized", 0.85
    if any(x in t for x in ["relaxed", "loose", "wide-leg", "wide leg"]):
        return "relaxed", 0.8
    if any(x in t for x in ["slim", "skinny", "tailored", "fitted"]):
        return "slim", 0.8
    if any(x in t for x in ["regular", "straight", "classic"]):
        return "regular", 0.7
    return "unknown", 0.35


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate golden QA review set for fashion labels")
    ap.add_argument("--sample-size", type=int, default=300)
    ap.add_argument("--pool-size", type=int, default=2000, help="How many products to pull before sampling")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-dir", type=str, default="data/eval")
    args = ap.parse_args()

    client = get_client()
    classifier = ProductClassifier()
    random.seed(args.seed)

    resp = (
        client.table("products")
        .select("id,name,brand,category,gender,primary_image_url,source_url,description,gender_confidence,category_confidence")
        .order("updated_at", desc=True)
        .limit(max(args.pool_size, args.sample_size))
        .execute()
    )
    products = resp.data or []
    if not products:
        raise RuntimeError("No products found")

    if len(products) > args.sample_size:
        sample = random.sample(products, args.sample_size)
    else:
        sample = products

    style_resp = (
        client.table("product_style_attributes")
        .select("product_id,style_tags,occasion_tags,fabric_tags")
        .in_("product_id", [p["id"] for p in sample[:1000]])
        .execute()
    )
    style_map = {row["product_id"]: row for row in (style_resp.data or [])}

    out_rows: list[dict[str, Any]] = []
    for p in sample:
        text_blob = " ".join([
            str(p.get("name") or ""),
            str(p.get("description") or ""),
            " ".join((style_map.get(p["id"], {}) or {}).get("style_tags") or []),
        ])
        pred_cat, cat_src, cat_conf = classifier.classify_category(
            name=str(p.get("name") or ""),
            raw_category=str(p.get("category") or ""),
            brand=str(p.get("brand") or ""),
            description=str(p.get("description") or "")[:1000] if p.get("description") else None,
        )
        pred_gender, gender_src, gender_conf = classifier.classify_gender(
            raw_data={},
            name=str(p.get("name") or ""),
            canonical_url=p.get("source_url"),
            source=p.get("brand"),
        )
        pattern_label, pattern_conf = _guess_pattern(text_blob)
        fit_label, fit_conf = _guess_fit_vibe(text_blob)

        out_rows.append({
            "product_id": p.get("id"),
            "name": p.get("name"),
            "brand": p.get("brand"),
            "primary_image_url": p.get("primary_image_url"),
            "source_url": p.get("source_url"),
            "current_gender": _normalize_gender(str(p.get("gender") or "unknown")),
            "current_gender_confidence": p.get("gender_confidence"),
            "current_category": (p.get("category") or "").strip().lower() if p.get("category") else None,
            "current_category_confidence": p.get("category_confidence"),
            "pred_gender": _normalize_gender(pred_gender),
            "pred_gender_confidence": round(float(gender_conf), 4),
            "pred_gender_source": gender_src,
            "pred_category": pred_cat,
            "pred_category_confidence": round(float(cat_conf), 4),
            "pred_category_source": cat_src,
            "pred_pattern": pattern_label,
            "pred_pattern_confidence": round(float(pattern_conf), 4),
            "pred_fit_vibe": fit_label,
            "pred_fit_vibe_confidence": round(float(fit_conf), 4),
            "style_tags": ",".join((style_map.get(p["id"], {}) or {}).get("style_tags") or []),
            "occasion_tags": ",".join((style_map.get(p["id"], {}) or {}).get("occasion_tags") or []),
            "fabric_tags": ",".join((style_map.get(p["id"], {}) or {}).get("fabric_tags") or []),
            "qa_gender": "",
            "qa_category": "",
            "qa_pattern": "",
            "qa_fit_vibe": "",
            "qa_notes": "",
        })

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = Path(__file__).resolve().parent / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _utc_stamp()
    csv_path = out_dir / f"golden_qa_seed_{len(out_rows)}_{stamp}.csv"
    jsonl_path = out_dir / f"golden_qa_seed_{len(out_rows)}_{stamp}.jsonl"

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)

    with jsonl_path.open("w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"Wrote {len(out_rows)} rows")
    print(f"CSV:   {csv_path}")
    print(f"JSONL: {jsonl_path}")


if __name__ == "__main__":
    main()

