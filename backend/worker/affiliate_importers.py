"""Affiliate feed importer scaffolding with provider-specific adapters.

These adapters are intentionally conservative:
- normalize disparate provider fields into a common offer shape
- support live imports when credentials exist
- fail clearly when credentials are missing or provider response formats change

Network access may be restricted in local dev; callers should handle exceptions.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Iterable, Optional
from urllib.parse import urlencode, urlparse, parse_qsl, urlunparse
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace("$", "").replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except Exception:
        return None


def _normalize_offer(
    *,
    network: str,
    retailer: Optional[str],
    sku: Any,
    name: Any,
    category: Any = None,
    gender: Any = None,
    price: Any = None,
    currency: Any = "USD",
    image_url: Any = None,
    product_url: Any = None,
    description: Any = None,
    commission_rate: Any = None,
    raw_payload: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    if not sku or not name:
        return None
    return {
        "network": network,
        "retailer": (str(retailer).strip() if retailer else "unknown"),
        "external_sku": str(sku).strip(),
        "name": str(name).strip(),
        "category": str(category).strip().lower() if category else None,
        "gender": str(gender).strip().lower() if gender else None,
        "price": _to_float(price),
        "currency": str(currency or "USD").strip().upper(),
        "image_url": str(image_url).strip() if image_url else None,
        "product_url": str(product_url).strip() if product_url else None,
        "description": str(description).strip() if description else None,
        "commission_rate": _to_float(commission_rate),
        "raw_payload": raw_payload or {},
    }


def _iter_list_payload(payload: Any) -> Iterable[dict[str, Any]]:
    if isinstance(payload, list):
        for row in payload:
            if isinstance(row, dict):
                yield row
        return
    if isinstance(payload, dict):
        for key in ("items", "offers", "results", "data", "records", "products"):
            value = payload.get(key)
            if isinstance(value, list):
                for row in value:
                    if isinstance(row, dict):
                        yield row
                return
    return


class BaseAffiliateImporter:
    network = "base"

    def _http_get(self, url: str, *, headers: Optional[dict[str, str]] = None, params: Optional[dict[str, Any]] = None) -> Any:
        final_url = url
        if params:
            parsed = urlparse(url)
            q = dict(parse_qsl(parsed.query, keep_blank_values=True))
            q.update({k: v for k, v in params.items() if v is not None})
            final_url = urlunparse(parsed._replace(query=urlencode(q, doseq=True)))

        req = Request(final_url, headers=headers or {}, method="GET")
        with urlopen(req, timeout=30) as resp:
            status = getattr(resp, "status", 200)
            if status >= 400:
                raise RuntimeError(f"HTTP {status} from {self.network}")
            body_bytes = resp.read()
            body_text = body_bytes.decode("utf-8", errors="replace")
            content_type = (resp.headers.get("content-type") or "").lower()
        if "application/json" in content_type or body_text[:1] in ("{", "["):
            return json.loads(body_text)
        raise RuntimeError(f"Unsupported response format from {self.network}: {content_type or 'unknown'}")

    def fetch(self, *, source_url: Optional[str], retailer: Optional[str], max_items: int) -> list[dict[str, Any]]:
        raise NotImplementedError


class RakutenImporter(BaseAffiliateImporter):
    network = "rakuten"

    def fetch(self, *, source_url: Optional[str], retailer: Optional[str], max_items: int) -> list[dict[str, Any]]:
        api_key = os.getenv("RAKUTEN_ADVERTISING_API_KEY")
        api_secret = os.getenv("RAKUTEN_ADVERTISING_API_SECRET")
        if not api_key or not api_secret:
            raise RuntimeError("Rakuten credentials missing")

        # Placeholder endpoint contract; allows source_url override for provider feed URL.
        url = source_url or os.getenv("RAKUTEN_FEED_URL") or ""
        if not url:
            raise RuntimeError("Rakuten feed URL missing (source_url or RAKUTEN_FEED_URL)")

        payload = self._http_get(url, headers={"Authorization": f"Bearer {api_key}"})
        out: list[dict[str, Any]] = []
        for row in _iter_list_payload(payload):
            item = _normalize_offer(
                network=self.network,
                retailer=retailer or row.get("advertiserName") or row.get("merchant") or row.get("brand"),
                sku=row.get("sku") or row.get("id") or row.get("mid"),
                name=row.get("name") or row.get("productName") or row.get("title"),
                category=row.get("category") or row.get("productCategory"),
                gender=row.get("gender"),
                price=row.get("price") or row.get("salePrice"),
                currency=row.get("currency"),
                image_url=row.get("imageUrl") or row.get("image"),
                product_url=row.get("url") or row.get("productUrl") or row.get("link"),
                description=row.get("description"),
                commission_rate=row.get("commissionRate"),
                raw_payload=row,
            )
            if item:
                out.append(item)
            if len(out) >= max_items:
                break
        return out


class ShareASaleImporter(BaseAffiliateImporter):
    network = "sharesale"

    def fetch(self, *, source_url: Optional[str], retailer: Optional[str], max_items: int) -> list[dict[str, Any]]:
        token = os.getenv("SHAREASALE_API_TOKEN")
        affiliate_id = os.getenv("SHAREASALE_AFFILIATE_ID")
        if not token or not affiliate_id:
            raise RuntimeError("ShareASale credentials missing")

        url = source_url or os.getenv("SHAREASALE_FEED_URL") or ""
        if not url:
            raise RuntimeError("ShareASale feed URL missing (source_url or SHAREASALE_FEED_URL)")

        payload = self._http_get(url, headers={"x-api-token": token, "x-affiliate-id": affiliate_id})
        out: list[dict[str, Any]] = []
        for row in _iter_list_payload(payload):
            item = _normalize_offer(
                network=self.network,
                retailer=retailer or row.get("merchant_name") or row.get("merchant") or row.get("brand"),
                sku=row.get("sku") or row.get("product_id") or row.get("id"),
                name=row.get("name") or row.get("product_name") or row.get("title"),
                category=row.get("category") or row.get("merchant_category"),
                gender=row.get("gender"),
                price=row.get("price") or row.get("current_price"),
                currency=row.get("currency"),
                image_url=row.get("image_url") or row.get("image"),
                product_url=row.get("product_url") or row.get("url") or row.get("tracking_url"),
                description=row.get("description"),
                commission_rate=row.get("commission_rate"),
                raw_payload=row,
            )
            if item:
                out.append(item)
            if len(out) >= max_items:
                break
        return out


class CjImporter(BaseAffiliateImporter):
    network = "cj"

    def fetch(self, *, source_url: Optional[str], retailer: Optional[str], max_items: int) -> list[dict[str, Any]]:
        token = os.getenv("CJ_PERSONAL_ACCESS_TOKEN")
        website_id = os.getenv("CJ_WEBSITE_ID")
        if not token or not website_id:
            raise RuntimeError("CJ credentials missing")

        base_url = source_url or os.getenv("CJ_FEED_URL")
        if not base_url:
            raise RuntimeError("CJ feed URL missing (source_url or CJ_FEED_URL)")

        params = {"website-id": website_id, "records-per-page": min(max_items, 1000)}
        if retailer:
            params["advertiser-name"] = retailer
        payload = self._http_get(base_url, headers={"Authorization": f"Bearer {token}"}, params=params)
        out: list[dict[str, Any]] = []
        for row in _iter_list_payload(payload):
            item = _normalize_offer(
                network=self.network,
                retailer=retailer or row.get("advertiserName") or row.get("merchant") or row.get("brand"),
                sku=row.get("sku") or row.get("id") or row.get("manufacturerSku"),
                name=row.get("name") or row.get("title"),
                category=row.get("category") or row.get("productType"),
                gender=row.get("gender"),
                price=row.get("price") or row.get("salePrice"),
                currency=row.get("currency"),
                image_url=row.get("imageUrl") or row.get("image"),
                product_url=row.get("buyUrl") or row.get("url") or row.get("link"),
                description=row.get("description"),
                commission_rate=row.get("commissionRate"),
                raw_payload=row,
            )
            if item:
                out.append(item)
            if len(out) >= max_items:
                break
        return out


IMPORTER_MAP = {
    "rakuten": RakutenImporter,
    "sharesale": ShareASaleImporter,
    "cj": CjImporter,
}


def import_network_feed(*, network: str, source_url: Optional[str] = None, retailer: Optional[str] = None, max_items: int = 500) -> list[dict[str, Any]]:
    nw = (network or "").strip().lower()
    importer_cls = IMPORTER_MAP.get(nw)
    if not importer_cls:
        raise RuntimeError(f"Unsupported affiliate network: {network}")
    importer = importer_cls()
    items = importer.fetch(source_url=source_url, retailer=retailer, max_items=max_items)
    # Drop empty/invalid rows and normalize duplicates by (retailer, external_sku).
    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for row in items:
        if not row or not row.get("name") or not row.get("external_sku"):
            continue
        key = (str(row.get("retailer") or "unknown").lower(), str(row.get("external_sku")))
        deduped[key] = row
    return list(deduped.values())
