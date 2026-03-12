#!/usr/bin/env python3
"""
Probe candidate Shopify brand domains for robots.txt and /products.json availability.

This is a low-cost local validator before adding new brands to scrape_single_store.py.

Usage:
  python3 scripts/probe_shopify_candidates.py \
    --manifest backend/data/shopify_brand_candidates.json \
    --out backend/data/eval/shopify_candidate_probe_report.json
"""

from __future__ import annotations

import argparse
import json
import ssl
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


UA = "Mozilla/5.0 (compatible; AIStylistBot/1.0; local-probe)"


def _fetch(url: str, timeout: float = 8.0) -> dict[str, Any]:
    req = Request(url, headers={"User-Agent": UA})
    started = time.time()
    try:
        with urlopen(req, timeout=timeout, context=ssl.create_default_context()) as resp:
            body = resp.read()
            return {
                "ok": True,
                "status": getattr(resp, "status", 200),
                "headers": dict(resp.headers.items()),
                "body": body,
                "elapsed_ms": round((time.time() - started) * 1000, 1),
            }
    except HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return {
            "ok": False,
            "status": getattr(e, "code", None),
            "error": str(e),
            "body": body,
            "elapsed_ms": round((time.time() - started) * 1000, 1),
        }
    except URLError as e:
        return {
            "ok": False,
            "status": None,
            "error": str(e),
            "body": b"",
            "elapsed_ms": round((time.time() - started) * 1000, 1),
        }


def _probe_domain(domain: str) -> dict[str, Any]:
    robots_url = f"https://{domain}/robots.txt"
    products_url = f"https://{domain}/products.json?limit=1&page=1"

    robots = _fetch(robots_url)
    robots_text = (robots.get("body") or b"").decode("utf-8", errors="ignore")[:5000]
    products = _fetch(products_url)
    body_text = (products.get("body") or b"").decode("utf-8", errors="ignore")

    parsed_products = None
    product_count = None
    sample_title = None
    body_prefix = body_text[:500]
    if products.get("ok"):
        try:
            parsed_products = json.loads(body_text)
            product_list = parsed_products.get("products") if isinstance(parsed_products, dict) else None
            if isinstance(product_list, list):
                product_count = len(product_list)
                if product_list and isinstance(product_list[0], dict):
                    sample_title = product_list[0].get("title")
        except Exception:
            pass

    robots_disallow_products_json = None
    if robots_text:
        low = robots_text.lower()
        robots_disallow_products_json = ("/products.json" in low and "disallow" in low)

    likely_shopify = bool(
        (products.get("ok") and product_count is not None)
        or ("shopify" in (body_prefix or "").lower())
    )

    return {
        "domain": domain,
        "robots": {
            "url": robots_url,
            "ok": robots.get("ok"),
            "status": robots.get("status"),
            "elapsed_ms": robots.get("elapsed_ms"),
            "disallow_products_json_signal": robots_disallow_products_json,
            "preview": robots_text[:1000] if robots_text else None,
        },
        "products_json": {
            "url": products_url,
            "ok": products.get("ok"),
            "status": products.get("status"),
            "elapsed_ms": products.get("elapsed_ms"),
            "json_products_len": product_count,
            "sample_title": sample_title,
            "body_preview": body_prefix if not products.get("ok") else None,
            "error": products.get("error"),
        },
        "assessment": {
            "likely_shopify_products_endpoint": likely_shopify,
            "recommended_next_step": (
                "validate_manually_then_add_to_scrape_single_store"
                if products.get("ok") and product_count is not None
                else "manual_feed_or_jsonld_ingest"
            ),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Probe Shopify candidate domains")
    ap.add_argument("--manifest", required=True, help="Path to shopify_brand_candidates.json")
    ap.add_argument("--out", default=None, help="Optional output JSON path")
    args = ap.parse_args()

    manifest_path = Path(args.manifest).expanduser().resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    candidates = []
    for section in ("current_supported_in_scrape_single_store", "proposed_candidates"):
        for row in manifest.get(section, []):
            if isinstance(row, dict) and row.get("domain"):
                candidates.append(row)

    report = {
        "manifest": str(manifest_path),
        "count": len(candidates),
        "results": [],
    }
    for row in candidates:
        domain = row["domain"]
        print(f"Probing {domain} ...")
        result = _probe_domain(domain)
        result["brand_key"] = row.get("key")
        result["priority"] = row.get("priority")
        report["results"].append(result)

    out_path = Path(args.out).expanduser().resolve() if args.out else None
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nWrote report: {out_path}")
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

