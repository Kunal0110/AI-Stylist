"""
Product style/fabric/occasion attribute extraction.

Primary:
- LLM extraction from product text
Fallback:
- deterministic keyword tagging
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)


class StyleAttributeExtractor:
    def __init__(self):
        self.enabled = os.getenv("STYLE_ATTR_LLM_ENABLED", "true").lower() == "true"
        self.model = os.getenv("STYLE_ATTR_LLM_MODEL", "gpt-4o-mini")
        self.client = None
        if self.enabled and os.getenv("OPENAI_API_KEY"):
            try:
                from openai import OpenAI
                self.client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            except Exception:
                self.client = None

    def extract(self, *, name: str, description: str | None, category: str | None, brand: str | None) -> dict[str, Any]:
        text_blob = " ".join([name or "", description or "", category or "", brand or ""]).strip()
        fallback = self._deterministic_tags(text_blob)
        if not self.client:
            return {**fallback, "source": "keyword_rules", "confidence": 0.55}

        try:
            prompt = (
                "Extract concise fashion attributes from product text.\n"
                "Return strict JSON with keys: style_tags, fabric_tags, occasion_tags, color_theory_tags, confidence.\n"
                "Each tags field must be an array of short lowercase strings (max 8 items per field).\n"
                f"Text: {text_blob[:2400]}"
            )
            payload = self._call_llm(prompt)
            if payload:
                normalized = self._normalize_payload(payload)
                if normalized:
                    normalized["source"] = "llm_text_extraction"
                    return normalized
        except Exception as e:
            logger.info(f"Style attribute LLM extraction fallback: {e}")

        return {**fallback, "source": "keyword_rules_fallback", "confidence": 0.52}

    def _call_llm(self, prompt: str) -> dict[str, Any] | None:
        # OpenAI SDK compatibility: responses API on newer versions, chat.completions on older.
        if hasattr(self.client, "responses"):
            resp = self.client.responses.create(model=self.model, input=prompt, max_output_tokens=300)
            txt = (getattr(resp, "output_text", "") or "").strip()
        else:
            chat = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=300,
            )
            txt = (chat.choices[0].message.content or "").strip() if chat.choices else ""
        if not txt:
            return None
        if "```" in txt:
            txt = txt.replace("```json", "").replace("```", "").strip()
        try:
            parsed = json.loads(txt)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    def _normalize_payload(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        def tags(key: str) -> list[str]:
            raw = payload.get(key) or []
            if not isinstance(raw, list):
                return []
            out = []
            for v in raw:
                if not isinstance(v, str):
                    continue
                t = re.sub(r"\s+", " ", v.strip().lower())
                if t and t not in out:
                    out.append(t)
            return out[:8]

        confidence = payload.get("confidence")
        try:
            conf = float(confidence)
        except Exception:
            conf = 0.66

        result = {
            "style_tags": tags("style_tags"),
            "fabric_tags": tags("fabric_tags"),
            "occasion_tags": tags("occasion_tags"),
            "color_theory_tags": tags("color_theory_tags"),
            "confidence": max(0.0, min(1.0, conf)),
        }
        if any(result[k] for k in ("style_tags", "fabric_tags", "occasion_tags", "color_theory_tags")):
            return result
        return None

    def _deterministic_tags(self, text: str) -> dict[str, Any]:
        t = (text or "").lower()

        def pick(mapping: dict[str, list[str]]) -> list[str]:
            out = []
            for tag, terms in mapping.items():
                if any(term in t for term in terms):
                    out.append(tag)
            return out[:8]

        style_map = {
            "minimal": ["minimal", "clean", "simple", "essential"],
            "streetwear": ["street", "oversized", "graphic", "cargo"],
            "tailored": ["tailored", "slim fit", "structured", "blazer", "suit"],
            "casual": ["casual", "everyday", "basic", "relaxed"],
            "athleisure": ["athletic", "active", "workout", "performance"],
        }
        fabric_map = {
            "cotton": ["cotton"],
            "linen": ["linen"],
            "denim": ["denim"],
            "wool": ["wool", "merino", "cashmere"],
            "polyester": ["polyester", "recycled poly"],
        }
        occ_map = {
            "work": ["office", "work", "professional"],
            "casual": ["casual", "daily", "everyday"],
            "travel": ["travel", "packable"],
            "formal": ["formal", "wedding", "event", "evening"],
            "active": ["gym", "running", "training", "workout"],
        }
        color_map = {
            "monochrome": ["black", "white", "grey", "gray", "charcoal"],
            "tonal": ["navy", "beige", "earth", "neutral"],
            "contrast-friendly": ["stripe", "colorblock", "contrast"],
        }

        return {
            "style_tags": pick(style_map),
            "fabric_tags": pick(fabric_map),
            "occasion_tags": pick(occ_map),
            "color_theory_tags": pick(color_map),
        }

