"""
Product classifier for category/gender normalization.

Hybrid strategy:
1) Deterministic taxonomy + rule-based inference (fast, offline, stable)
2) Optional LLM fallback for ambiguous rows (only when enabled + key present)
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from worker.category_taxonomy import infer_category, canonical_categories
from worker.gender_inference import infer_gender


class ProductClassifier:
    def __init__(self):
        self.llm_enabled = os.getenv("PRODUCT_CLASSIFIER_LLM_ENABLED", "true").lower() == "true"
        self.model = os.getenv("PRODUCT_CLASSIFIER_LLM_MODEL", "gpt-4o-mini")
        self._client = None
        if self.llm_enabled and os.getenv("OPENAI_API_KEY"):
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            except Exception:
                self._client = None

    def classify_category(
        self,
        *,
        name: str,
        raw_category: Optional[str] = None,
        brand: Optional[str] = None,
        description: Optional[str] = None,
    ) -> tuple[str, str, float]:
        deterministic = infer_category(name=name, raw_category=raw_category)
        if deterministic != "apparel":
            return deterministic, "taxonomy", 0.95

        if not self._client:
            return deterministic, "taxonomy_fallback", 0.45

        try:
            prompt = (
                "Classify this product into exactly one canonical category.\n"
                f"Allowed categories: {', '.join(canonical_categories())}\n"
                "Return strict JSON: {\"category\":\"...\"}\n"
                f"Name: {name}\n"
                f"Raw Category: {raw_category or ''}\n"
                f"Brand: {brand or ''}\n"
                f"Description: {description or ''}"
            )
            if hasattr(self._client, "responses"):
                resp = self._client.responses.create(
                    model=self.model,
                    input=prompt,
                    max_output_tokens=80,
                )
                text = (getattr(resp, "output_text", "") or "").strip()
            else:
                chat = self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    max_tokens=80,
                )
                text = (chat.choices[0].message.content or "").strip() if chat.choices else ""
            if "```" in text:
                text = text.replace("```json", "").replace("```", "").strip()
            payload = json.loads(text) if text else {}
            category = str(payload.get("category") or "").strip().lower()
            if category in set(canonical_categories()):
                return category, "llm", 0.80
        except Exception:
            pass

        return deterministic, "taxonomy_fallback", 0.45

    def classify_gender(
        self,
        *,
        raw_data: dict[str, Any],
        name: str,
        canonical_url: Optional[str] = None,
        source: Optional[str] = None,
    ) -> tuple[str, str, float]:
        deterministic = infer_gender(
            raw_data=raw_data,
            normalized_title=name,
            canonical_url=canonical_url,
            source=source,
        )
        if deterministic != "unisex":
            return deterministic, "rules", 0.92
        if not self._client:
            return deterministic, "rules_fallback", 0.50

        try:
            prompt = (
                "Classify target gender for this fashion product as one of: men, women, unisex.\n"
                "Return strict JSON: {\"gender\":\"men|women|unisex\"}\n"
                f"Name: {name}\n"
                f"Source: {source or ''}\n"
                f"URL: {canonical_url or ''}\n"
                f"Raw fields: {json.dumps(raw_data)[:1500]}"
            )
            if hasattr(self._client, "responses"):
                resp = self._client.responses.create(
                    model=self.model,
                    input=prompt,
                    max_output_tokens=80,
                )
                text = (getattr(resp, "output_text", "") or "").strip()
            else:
                chat = self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    max_tokens=80,
                )
                text = (chat.choices[0].message.content or "").strip() if chat.choices else ""
            if "```" in text:
                text = text.replace("```json", "").replace("```", "").strip()
            payload = json.loads(text) if text else {}
            gender = str(payload.get("gender") or "").strip().lower()
            if gender in {"men", "women", "unisex"}:
                return gender, "llm", 0.78
        except Exception:
            pass

        return deterministic, "rules_fallback", 0.50
