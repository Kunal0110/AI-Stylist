"""
Live catalog retriever (RAG/web-augmented candidates).

Strategy:
  1) Return cached candidates from `web_candidate_cache` if present.
  2) If provider keys exist, query external provider (SerpAPI/Brave placeholders).
  3) Fallback to internal product catalog query when web provider is unavailable.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

import requests
import numpy as np
from worker.gender_inference import infer_gender

logger = logging.getLogger(__name__)

CACHE_TTL_HOURS = int(os.getenv("WEB_CANDIDATE_CACHE_TTL_HOURS", "24"))
FALLBACK_SCAN_MULTIPLIER = int(os.getenv("LIVE_FALLBACK_SCAN_MULTIPLIER", "18"))
CACHE_SCHEMA_VERSION = "v2_strict_gender_outfit"


class LiveCatalogRetriever:
    def __init__(self, supabase, embedder=None):
        self.supabase = supabase
        self.embedder = embedder
        self.provider = os.getenv("WEB_SEARCH_PROVIDER", "internal_fallback").lower()

    def fetch_candidates(
        self,
        query_text: str,
        target_category: str | None,
        max_price: float | None,
        brand_hint: str | None = None,
        gender_hint: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        cache_key = self._cache_key(query_text, target_category, max_price, brand_hint, gender_hint)
        cached = self._get_cache(cache_key)
        if cached:
            return cached[:limit]

        if self.provider == "serpapi":
            candidates = self._fetch_serpapi(query_text, target_category, max_price, limit)
        elif self.provider == "brave":
            candidates = self._fetch_brave(query_text, target_category, max_price, limit)
        else:
            candidates = []

        if not candidates:
            candidates = self._internal_fallback(
                query_text=query_text,
                target_category=target_category,
                max_price=max_price,
                brand_hint=brand_hint,
                gender_hint=gender_hint,
                limit=limit,
            )

        candidates = self._normalize_and_embed(candidates)
        self._upsert_cache(cache_key, candidates)
        return candidates[:limit]

    def _normalize_and_embed(self, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Normalize candidate payload and generate lightweight embeddings on the fly."""
        out: list[dict[str, Any]] = []
        for row in candidates:
            skip_image_embedding = bool(row.get("skip_image_embedding"))
            name = self._normalize_text(row.get("name"))
            brand = self._normalize_text(row.get("brand"))
            category = self._normalize_text(row.get("category"))
            color = self._normalize_text(row.get("color"))

            normalized = {
                **row,
                "name": name or row.get("name"),
                "brand": brand or row.get("brand"),
                "category": category or row.get("category"),
                "color": color or row.get("color"),
            }
            normalized.pop("skip_image_embedding", None)

            text_blob = " ".join([
                normalized.get("brand") or "",
                normalized.get("name") or "",
                normalized.get("category") or "",
                normalized.get("color") or "",
            ]).strip()
            normalized["data_embedding"] = self._text_embedding(text_blob)
            normalized["normalization"] = {"normalized": True, "source": "live_catalog_retriever"}

            image_url = normalized.get("image_url")
            if self.embedder and image_url and not skip_image_embedding:
                try:
                    emb = self.embedder.generate_embedding_from_url(image_url, return_hash=False)
                    if emb.get("success") and emb.get("embedding") is not None:
                        normalized["image_embedding"] = emb["embedding"].tolist()
                except Exception:
                    pass

            out.append(normalized)
        return out

    def _normalize_text(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip().lower()
        text = re.sub(r"\s+", " ", text)
        return text or None

    def _text_embedding(self, text: str, dim: int = 64) -> list[float]:
        """
        Fast deterministic hash embedding for request-time enrichment/caching.
        This is used for lightweight candidate normalization, not catalog ranking.
        """
        if not text:
            return [0.0] * dim
        vec = np.zeros(dim, dtype=np.float32)
        tokens = [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]
        for tok in tokens:
            idx = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16) % dim
            vec[idx] += 1.0
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        return vec.tolist()

    def _cache_key(
        self,
        q: str,
        c: str | None,
        p: float | None,
        b: str | None = None,
        g: str | None = None,
    ) -> str:
        raw = f"{CACHE_SCHEMA_VERSION}|{q}|{c or ''}|{p or ''}|{(b or '').strip().lower()}|{(g or '').strip().lower()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def _get_cache(self, cache_key: str) -> list[dict[str, Any]]:
        try:
            now = datetime.now(timezone.utc)
            result = (
                self.supabase.table("web_candidate_cache")
                .select("candidates, expires_at")
                .eq("cache_key", cache_key)
                .single()
                .execute()
            )
            row = result.data or {}
            expires_at = row.get("expires_at")
            if not expires_at:
                return []
            exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp < now:
                return []
            return row.get("candidates") or []
        except Exception:
            return []

    def _upsert_cache(self, cache_key: str, candidates: list[dict[str, Any]]) -> None:
        try:
            now = datetime.now(timezone.utc)
            exp = now + timedelta(hours=CACHE_TTL_HOURS)
            self.supabase.table("web_candidate_cache").upsert({
                "cache_key": cache_key,
                "candidates": candidates,
                "created_at": now.isoformat(),
                "expires_at": exp.isoformat(),
            }, on_conflict="cache_key").execute()
        except Exception as e:
            logger.debug(f"web cache upsert skipped: {e}")

    def _fetch_serpapi(self, query_text: str, target_category: str | None, max_price: float | None, limit: int) -> list[dict]:
        key = os.getenv("SERPAPI_API_KEY")
        if not key:
            return []
        q = f"{query_text} {target_category or ''} clothing"
        params = {
            "engine": "google_shopping",
            "q": q,
            "api_key": key,
        }
        try:
            resp = requests.get("https://serpapi.com/search.json", params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            out: list[dict] = []
            for item in (data.get("shopping_results") or [])[:limit]:
                price = self._to_price(item.get("price"))
                if max_price is not None and price is not None and price > max_price:
                    continue
                out.append({
                    "source_id": f"live-serpapi-{hashlib.md5(str(item).encode()).hexdigest()[:12]}",
                    "product_id": "",
                    "name": item.get("title") or "Product",
                    "brand": item.get("source") or "Web",
                    "category": target_category or "apparel",
                    "color": None,
                    "price": price,
                    "image_url": item.get("thumbnail"),
                    "buy_url": item.get("product_link") or item.get("link"),
                    "similarity": 0.58,
                    "source_type": "live_web",
                })
            return out
        except Exception as e:
            logger.warning(f"serpapi fetch failed: {e}")
            return []

    def _fetch_brave(self, query_text: str, target_category: str | None, max_price: float | None, limit: int) -> list[dict]:
        key = os.getenv("BRAVE_SEARCH_API_KEY")
        if not key:
            return []
        try:
            q = f"{query_text} {target_category or ''} buy"
            headers = {"X-Subscription-Token": key}
            params = {"q": q, "count": limit}
            resp = requests.get("https://api.search.brave.com/res/v1/web/search", headers=headers, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            out: list[dict] = []
            for i, item in enumerate((data.get("web", {}).get("results") or [])[:limit]):
                out.append({
                    "source_id": f"live-brave-{i}",
                    "product_id": "",
                    "name": item.get("title") or "Product",
                    "brand": "Web",
                    "category": target_category or "apparel",
                    "color": None,
                    "price": None if max_price is None else min(max_price, 99.0),
                    "image_url": None,
                    "buy_url": item.get("url"),
                    "similarity": 0.5,
                    "source_type": "live_web",
                })
            return out
        except Exception as e:
            logger.warning(f"brave fetch failed: {e}")
            return []

    def _internal_fallback(
        self,
        query_text: str,
        target_category: str | None,
        max_price: float | None,
        brand_hint: str | None,
        gender_hint: str | None,
        limit: int,
    ) -> list[dict]:
        """
        Safe fallback for missing provider keys:
        - avoid fragile PostgREST filter chains
        - fetch a stable slice and rank in Python by intent signals
        """
        scan_limit = max(180, limit * FALLBACK_SCAN_MULTIPLIER)
        result = (
            self.supabase.table("products")
            .select("id,name,brand,category,gender,price,primary_image_url,source_url")
            .order("brand")
            .limit(scan_limit)
            .execute()
        )
        rows = result.data or []

        q_tokens = self._tokenize(query_text)
        brand_q = (brand_hint or "").strip().lower()
        gender_q = (gender_hint or "").strip().lower()
        target_q = (target_category or "").strip().lower()

        try:
            from worker.category_taxonomy import infer_category, canonicalize_category, is_family_category, family_children
            requested = canonicalize_category(target_q) or target_q
            requested_children = family_children(requested) if requested and is_family_category(requested) else set()
        except Exception:
            infer_category = lambda name, raw_category=None: (raw_category or "apparel")  # type: ignore
            requested = target_q
            requested_children = set()

        strict_brand_rows = []
        if brand_q:
            strict_brand_rows = [r for r in rows if brand_q in ((r.get("brand") or "").strip().lower())]
        candidate_pool = strict_brand_rows if strict_brand_rows else rows

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in candidate_pool:
            try:
                price = row.get("price")
                if max_price is not None and price is not None and float(price) > float(max_price):
                    continue
            except Exception:
                pass

            row_name = (row.get("name") or "").strip()
            row_brand = (row.get("brand") or "").strip()
            row_category = (row.get("category") or "").strip()
            row_gender = (row.get("gender") or "").strip().lower()
            inferred_gender = infer_gender(
                normalized_title=row_name,
                canonical_url=(row.get("source_url") or ""),
                source=row_brand,
            ).strip().lower()
            effective_gender = row_gender
            if inferred_gender == "men":
                effective_gender = "male"
            elif inferred_gender == "women":
                effective_gender = "female"
            elif inferred_gender == "unisex" and not effective_gender:
                effective_gender = "unisex"
            row_text = f"{row_brand} {row_name} {row_category}".lower()
            row_tokens = self._tokenize(row_text)

            score = 0.0
            row_canonical = infer_category(row_name, row_category).strip().lower()

            if brand_q:
                if brand_q in row_brand.lower():
                    score += 6.0
                elif strict_brand_rows:
                    continue

            if requested:
                if row_canonical == requested:
                    score += 4.0
                elif requested_children and row_canonical in requested_children:
                    score += 3.0
                elif requested in row_tokens:
                    score += 1.5

            if q_tokens:
                overlap = len(q_tokens & row_tokens)
                score += min(2.5, overlap * 0.55)

            if gender_q:
                if gender_q in {"male", "men", "man"} and effective_gender in {"male", "men", "man", "unisex"}:
                    score += 1.1
                elif gender_q in {"female", "women", "woman"} and effective_gender in {"female", "women", "woman", "unisex"}:
                    score += 1.1
                elif gender_q == "unisex":
                    if effective_gender != "unisex":
                        continue
                else:
                    # Hard exclude opposite-gender rows for user-facing recommendations.
                    if effective_gender and effective_gender not in {"unisex"}:
                        continue

            if row.get("primary_image_url"):
                score += 0.2
            if row.get("price") is not None:
                score += 0.1

            if requested and not strict_brand_rows:
                # Keep weakly relevant items when there's no exact category hit,
                # but avoid complete noise.
                if row_canonical != requested and score < 0.9:
                    continue

            scored.append((score, row))

        scored.sort(key=lambda x: x[0], reverse=True)
        out: list[dict] = []
        for score, row in scored[:limit]:
            out.append({
                "source_id": f"internal-live-{row['id']}",
                "product_id": row.get("id", ""),
                "name": row.get("name", ""),
                "brand": row.get("brand", ""),
                "category": row.get("category", target_category or "apparel"),
                "color": None,
                "price": row.get("price"),
                "image_url": row.get("primary_image_url"),
                "buy_url": None,
                "gender": effective_gender or row.get("gender"),
                "source_url": row.get("source_url"),
                "similarity": max(0.42, min(0.86, 0.46 + (score / 20.0))),
                "source_type": "live_web",
                "skip_image_embedding": True,
            })
        return out

    def _tokenize(self, text: Optional[str]) -> set[str]:
        if not text:
            return set()
        stop = {
            "the", "and", "for", "with", "from", "that", "this", "what", "show", "find",
            "buy", "clothing", "clothes", "products", "product", "matching", "match",
        }
        tokens = {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t and len(t) >= 2}
        return {t for t in tokens if t not in stop}

    def _to_price(self, value: Any) -> float | None:
        if value is None:
            return None
        s = str(value)
        digits = "".join(ch for ch in s if ch.isdigit() or ch in ".")
        if not digits:
            return None
        try:
            return float(digits)
        except Exception:
            return None
