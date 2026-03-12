"""
Category intent classifier:
- deterministic taxonomy first
- optional LLM fallback for ambiguous requests
- optional Supabase cache table (`category_intent_cache`)
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from worker.category_taxonomy import canonicalize_category, canonical_categories


class CategoryIntentClassifier:
    def __init__(self, supabase=None):
        self.supabase = supabase
        self.enabled = os.getenv("CATEGORY_INTENT_LLM_ENABLED", "true").lower() == "true"
        self.model = os.getenv("CATEGORY_INTENT_MODEL", "gpt-4o-mini")
        self._client = None
        if self.enabled and os.getenv("OPENAI_API_KEY"):
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            except Exception:
                self._client = None

    def classify(self, category: str, query: Optional[str] = None) -> tuple[str, str, float]:
        raw = f"{(category or '').strip()} {(query or '').strip()}".strip().lower()
        if not raw:
            return "apparel", "default", 0.2

        cached = self._cache_get(raw)
        if cached:
            return cached["canonical"], "cache", float(cached.get("confidence") or 0.8)

        tax = canonicalize_category(raw)
        if tax:
            self._cache_set(raw, tax, 0.95, {"source": "taxonomy"})
            return tax, "taxonomy", 0.95

        llm = self._llm_classify(raw)
        if llm:
            self._cache_set(raw, llm, 0.8, {"source": "llm"})
            return llm, "llm", 0.8

        self._cache_set(raw, "apparel", 0.3, {"source": "fallback"})
        return "apparel", "fallback", 0.3

    def _llm_classify(self, text: str) -> Optional[str]:
        if not self._client:
            return None
        try:
            prompt = (
                "Classify apparel query into exactly one canonical category.\n"
                f"Allowed categories: {', '.join(canonical_categories())}\n"
                f"Query: {text}\n"
                "Return strict JSON: {\"category\":\"...\"}"
            )
            if hasattr(self._client, "responses"):
                resp = self._client.responses.create(
                    model=self.model,
                    input=prompt,
                    max_output_tokens=80,
                )
                out = (getattr(resp, "output_text", "") or "").strip()
            else:
                chat = self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    max_tokens=80,
                )
                out = (chat.choices[0].message.content or "").strip() if chat.choices else ""
            if "```" in out:
                out = out.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(out) if out else {}
            cat = parsed.get("category")
            if isinstance(cat, str):
                normalized = canonicalize_category(cat.strip().lower()) or cat.strip().lower()
                if normalized in set(canonical_categories()):
                    return normalized
            return None
        except Exception:
            return None

    def _cache_get(self, key: str) -> Optional[dict[str, Any]]:
        if not self.supabase:
            return None
        try:
            res = (
                self.supabase.table("category_intent_cache")
                .select("canonical,confidence")
                .eq("query_key", key)
                .single()
                .execute()
            )
            return res.data if res.data else None
        except Exception:
            return None

    def _cache_set(self, key: str, canonical: str, confidence: float, meta: dict[str, Any]) -> None:
        if not self.supabase:
            return
        try:
            self.supabase.table("category_intent_cache").upsert(
                {
                    "query_key": key,
                    "canonical": canonical,
                    "confidence": confidence,
                    "metadata": meta,
                },
                on_conflict="query_key",
            ).execute()
        except Exception:
            pass
