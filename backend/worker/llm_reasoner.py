"""
LLM stylist reasoning layer (post-ranking only).

This module generates short recommendation explanations that are:
  - occasion-aware
  - color-theory-aware

It does not change ranking scores.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from openai import OpenAI

logger = logging.getLogger(__name__)


class LLMStylistReasoner:
    def __init__(self):
        self.enabled = os.getenv("LLM_REASONING_ENABLED", "true").lower() == "true"
        self.model = os.getenv("LLM_REASONING_MODEL", "gpt-4o-mini")
        api_key = os.getenv("OPENAI_API_KEY")
        self.client = OpenAI(api_key=api_key) if (self.enabled and api_key) else None
        if self.enabled and not self.client:
            logger.info("LLM reasoning enabled but OPENAI_API_KEY missing; using deterministic fallback.")

    def enrich_explanations(
        self,
        source_item: dict[str, Any] | None,
        recommendations: list[Any],
        occasion: str | None = None,
    ) -> None:
        """
        Mutates recommendation objects by setting `.stylist_explanation`.
        """
        if not recommendations:
            return

        # Always provide deterministic explanation fallback.
        self._fill_fallback(source_item, recommendations, occasion)

        if not self.enabled or not self.client:
            return

        try:
            payload = [
                {
                    "source_id": r.source_id,
                    "name": r.name,
                    "brand": r.brand,
                    "category": r.category,
                    "color": r.color,
                    "fit_note": getattr(r, "fit_note", None),
                    "style_tags": getattr(r, "style_tags", []) or [],
                    "occasion_tags": getattr(r, "occasion_tags", []) or [],
                    "compatibility": getattr(r, "compatibility", {}) or {},
                }
                for r in recommendations[:10]
            ]
            source = {
                "category": (source_item or {}).get("category"),
                "color": (source_item or {}).get("color"),
                "fit_type": (source_item or {}).get("fit_type"),
            }

            prompt = (
                "You are a fashion stylist. Return JSON array with objects: "
                "[{source_id, explanation}]. "
                "Each explanation must be <= 22 words, practical, and UNIQUE per candidate. "
                "Use candidate-specific details (brand/category/color/fabric/style tags) and avoid repeating phrasing across items. "
                "Include one color cue (contrast, complement, monochrome, tonal) and one occasion cue when possible.\n"
                "Do not use generic filler like 'adds depth' or 'solid foundation'.\n"
                f"Source item: {json.dumps(source)}\n"
                f"Occasion: {occasion or 'everyday'}\n"
                f"Candidates: {json.dumps(payload)}"
            )

            if hasattr(self.client, "responses"):
                resp = self.client.responses.create(
                    model=self.model,
                    input=prompt,
                    max_output_tokens=500,
                )
                text = getattr(resp, "output_text", "") or ""
            else:
                chat = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.1,
                    max_tokens=500,
                )
                text = (chat.choices[0].message.content or "") if chat.choices else ""
            if not text:
                return
            parsed = self._parse_json_array(text)
            by_id = {x.get("source_id"): x.get("explanation") for x in parsed if x.get("source_id")}
            for r in recommendations:
                exp = by_id.get(r.source_id)
                if exp and isinstance(exp, str):
                    r.stylist_explanation = exp.strip()[:240]
        except Exception as e:
            logger.warning(f"LLM reasoning failed; retained deterministic fallback: {e}")

    def _fill_fallback(self, source_item: dict[str, Any] | None, recommendations: list[Any], occasion: str | None) -> None:
        src_color = (source_item or {}).get("color") or "neutral"
        src_cat = (source_item or {}).get("category") or "base piece"
        occasion_text = occasion or "everyday wear"
        for r in recommendations:
            rec_color = r.color or "balanced tone"
            color_rule = "tonal harmony" if rec_color == src_color else "complementary contrast"
            brand = getattr(r, "brand", None) or "this option"
            cat = getattr(r, "category", None) or "piece"
            r.stylist_explanation = (
                f"{brand} {cat} supports {color_rule} with your {src_cat}; easy to wear for {occasion_text} with balanced proportions."
            )

    def _parse_json_array(self, text: str) -> list[dict[str, Any]]:
        text = text.strip()
        # Accept either pure JSON or wrapped markdown.
        if "```" in text:
            text = text.replace("```json", "").replace("```", "").strip()
        try:
            data = json.loads(text)
            return data if isinstance(data, list) else []
        except Exception:
            return []
