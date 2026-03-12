"""
Recommendation intent parser for wardrobe uploads and outfit-building flows.

Purpose:
- Understand what the user wants from recommendations (target item type, occasion, etc.)
- Keep deterministic fallbacks if LLM is unavailable
- Reuse canonical category taxonomy via CategoryIntentClassifier
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

from worker.category_intent import CategoryIntentClassifier
from worker.category_taxonomy import canonical_categories, canonicalize_category


_OCCASION_KEYWORDS = [
    "casual",
    "office",
    "work",
    "formal",
    "wedding",
    "party",
    "date night",
    "date",
    "gym",
    "active",
    "travel",
    "vacation",
    "beach",
    "interview",
    "college",
    "school",
]

_FIT_KEYWORDS = [
    "slim",
    "regular",
    "relaxed",
    "oversized",
    "loose",
    "tailored",
    "straight",
    "skinny",
]

_COLOR_KEYWORDS = [
    "black",
    "white",
    "blue",
    "navy",
    "grey",
    "gray",
    "brown",
    "beige",
    "cream",
    "green",
    "olive",
    "red",
    "pink",
    "purple",
    "yellow",
    "orange",
]

_INTENT_FEW_SHOTS: list[dict[str, Any]] = [
    {
        "prompt": "Match this t-shirt with men's pants for office under $90",
        "upload_type_hint": "tshirts",
        "intent": {"target_category": "pants", "upload_category": "tshirts", "occasion": "office", "fit_type": None, "color": None, "max_price": 90, "query_text": "men's pants for office", "confidence": 0.95, "needs_clarification": False},
    },
    {
        "prompt": "Match this tshirt with men's bottom",
        "upload_type_hint": "tshirts",
        "intent": {"target_category": "bottoms", "upload_category": "tshirts", "occasion": None, "fit_type": None, "color": None, "max_price": None, "query_text": "men's bottom", "confidence": 0.98, "needs_clarification": False},
    },
    {
        "prompt": "I uploaded jeans, suggest shirts for date night",
        "upload_type_hint": "jeans",
        "intent": {"target_category": "shirts", "upload_category": "jeans", "occasion": "date night", "fit_type": None, "color": None, "max_price": None, "query_text": "shirts for date night", "confidence": 0.9, "needs_clarification": False},
    },
    {
        "prompt": "Find shoes that go with this black dress",
        "upload_type_hint": "dresses",
        "intent": {"target_category": "shoes", "upload_category": "dresses", "occasion": None, "fit_type": None, "color": None, "max_price": None, "query_text": "shoes that go with this black dress", "confidence": 0.96, "needs_clarification": False},
    },
    {
        "prompt": "What bottoms should I wear with this oversized tee?",
        "upload_type_hint": "tshirts",
        "intent": {"target_category": "bottoms", "upload_category": "tshirts", "occasion": None, "fit_type": "oversized", "color": None, "max_price": None, "query_text": "bottoms for oversized tee", "confidence": 0.88, "needs_clarification": False},
    },
    {
        "prompt": "Men's straight fit pants to match this graphic tee",
        "upload_type_hint": "tshirts",
        "intent": {"target_category": "pants", "upload_category": "tshirts", "occasion": None, "fit_type": "straight", "color": None, "max_price": None, "query_text": "men's straight fit pants", "confidence": 0.96, "needs_clarification": False},
    },
    {
        "prompt": "I want a navy layer for this white tee",
        "upload_type_hint": "tshirts",
        "intent": {"target_category": "outerwear", "upload_category": "tshirts", "occasion": None, "fit_type": None, "color": "navy", "max_price": None, "query_text": "navy layer", "confidence": 0.84, "needs_clarification": False},
    },
    {
        "prompt": "Can you suggest something for this shirt",
        "upload_type_hint": "shirts",
        "intent": {"target_category": None, "upload_category": "shirts", "occasion": None, "fit_type": None, "color": None, "max_price": None, "query_text": "suggest something for this shirt", "confidence": 0.42, "needs_clarification": True, "clarification_question": "What type of item do you want to match with this shirt (pants, shoes, outerwear, etc.)?"},
    },
]


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    s = str(value).strip()
    return s or None


def _extract_max_price(text: str) -> Optional[float]:
    if not text:
        return None
    patterns = [
        r"(?:under|below|less than|max(?:imum)?|budget(?: of)?)\s*\$?\s*(\d{1,5}(?:\.\d{1,2})?)",
        r"\$\s*(\d{1,5}(?:\.\d{1,2})?)",
    ]
    for pat in patterns:
        m = re.search(pat, text.lower())
        if m:
            try:
                value = float(m.group(1))
                if value > 0:
                    return value
            except Exception:
                return None
    return None


def _has_price_context(text: str) -> bool:
    t = (text or "").lower()
    return any(
        marker in t
        for marker in ["$", "under", "below", "less than", "budget", "max", "maximum", "price", "priced", "cost"]
    )


def _extract_desired_count(text: str) -> Optional[int]:
    t = (text or "").strip().lower()
    if not t:
        return None
    patterns = [
        r"\b(?:show|give|find|recommend|match)\s+(?:me\s+)?(\d{1,2})\s+[a-z][a-z\s-]*$",
        r"\bwith\s+(\d{1,2})\s+[a-z][a-z\s-]*$",
        r"^\s*(\d{1,2})\s+[a-z][a-z\s-]*$",
    ]
    for pat in patterns:
        m = re.search(pat, t)
        if not m:
            continue
        try:
            value = int(m.group(1))
        except Exception:
            continue
        if 1 <= value <= 50:
            return value
    return None


def _extract_first_keyword(text: str, keywords: list[str]) -> Optional[str]:
    t = (text or "").lower()
    for kw in keywords:
        if kw in t:
            return kw
    return None


def _category_mentions(text: str) -> list[tuple[int, str, str]]:
    s = (text or "").lower()
    if not s.strip():
        return []
    tokens = [(m.group(0), m.start()) for m in re.finditer(r"[a-z0-9]+(?:-[a-z0-9]+)?", s)]
    mentions: list[tuple[int, str, str]] = []
    seen: set[tuple[int, str]] = set()
    for i in range(len(tokens)):
        for n in range(4, 0, -1):
            if i + n > len(tokens):
                continue
            phrase = " ".join(tok for tok, _ in tokens[i:i + n])
            cat = canonicalize_category(phrase)
            if not cat:
                continue
            key = (tokens[i][1], cat)
            if key in seen:
                continue
            seen.add(key)
            mentions.append((tokens[i][1], phrase, cat))
            break
    mentions.sort(key=lambda x: x[0])
    return mentions


def _extract_target_phrase(goal_prompt: str) -> Optional[str]:
    s = (goal_prompt or "").strip().lower()
    if not s:
        return None
    patterns = [
        r"\b(?:match|pair|style|wear)\b.{0,40}?\bwith\b\s+(.+)$",
        r"\b(?:need|want|looking for|find|get)\b\s+(.+)$",
    ]
    for pat in patterns:
        m = re.search(pat, s)
        if not m:
            continue
        phrase = m.group(1).strip()
        # Trim common trailing qualifiers while preserving the product phrase.
        phrase = re.split(r"\b(?:for|under|below|max|budget)\b", phrase, maxsplit=1)[0].strip(" ,.")
        if phrase:
            return phrase[:160]
    return None


class RecommendationIntentParser:
    def __init__(self, supabase=None):
        self.supabase = supabase
        self.category_classifier = CategoryIntentClassifier(supabase=supabase)
        self.enabled = os.getenv("RECOMMENDATION_INTENT_LLM_ENABLED", "true").lower() == "true"
        self.model = os.getenv("RECOMMENDATION_INTENT_MODEL", "llama-3.3-70b-versatile")
        self._client = None
        if self.enabled and os.getenv("GROQ_API_KEY"):
            try:
                from groq import Groq
                self._client = Groq(api_key=os.getenv("GROQ_API_KEY"))
            except Exception:
                self._client = None

    def parse(
        self,
        *,
        goal_prompt: Optional[str],
        upload_type_hint: Optional[str] = None,
        explicit_target_category: Optional[str] = None,
        fallback_source_category: Optional[str] = None,
    ) -> dict[str, Any]:
        goal_prompt = _clean_text(goal_prompt)
        upload_type_hint = _clean_text(upload_type_hint)
        explicit_target_category = _clean_text(explicit_target_category)
        fallback_source_category = _clean_text(fallback_source_category)

        deterministic = self._deterministic_parse(
            goal_prompt=goal_prompt,
            upload_type_hint=upload_type_hint,
            explicit_target_category=explicit_target_category,
        )
        # LLM-first path; deterministic is fallback and guardrail.
        llm = self._llm_parse(goal_prompt=goal_prompt, upload_type_hint=upload_type_hint) if goal_prompt else None

        merged = dict(deterministic)
        source = deterministic.get("source", "deterministic")
        confidence = float(deterministic.get("confidence") or 0.45)

        if llm:
            merged = self._merge_intents(base=deterministic, llm=llm, goal_prompt=goal_prompt)
            source = str(merged.get("source") or "llm")
            confidence = float(merged.get("confidence") or confidence)

        if explicit_target_category:
            norm = canonicalize_category(explicit_target_category.lower()) or explicit_target_category.lower()
            merged["target_category"] = norm
            merged["target_category_source"] = "explicit"

        # If no target category but prompt is empty, avoid forcing source category.
        if not merged.get("target_category") and fallback_source_category:
            merged["target_category"] = None

        merged["raw_goal_prompt"] = goal_prompt
        merged["raw_upload_type_hint"] = upload_type_hint
        merged["confidence"] = round(float(confidence), 4)
        merged["source"] = source
        merged = self._apply_clarification(merged)
        return merged

    def _deterministic_parse(
        self,
        *,
        goal_prompt: Optional[str],
        upload_type_hint: Optional[str],
        explicit_target_category: Optional[str],
    ) -> dict[str, Any]:
        text = " ".join([x for x in [goal_prompt, explicit_target_category] if x]).strip()
        out: dict[str, Any] = {
            "target_category": None,
            "upload_category": None,
            "occasion": _extract_first_keyword(goal_prompt or "", _OCCASION_KEYWORDS),
            "color": _extract_first_keyword(goal_prompt or "", _COLOR_KEYWORDS),
            "fit_type": _extract_first_keyword(goal_prompt or "", _FIT_KEYWORDS),
            "max_price": _extract_max_price(goal_prompt or ""),
            "desired_count": _extract_desired_count(goal_prompt or ""),
            "query_text": _clean_text(goal_prompt),
            "source": "deterministic",
            "confidence": 0.45,
        }
        if out["desired_count"] is not None and not _has_price_context(goal_prompt or ""):
            out["max_price"] = None
        upload_cat = None
        if upload_type_hint:
            up_cat, up_src, up_conf = self.category_classifier.classify(upload_type_hint)
            upload_cat = up_cat
            out["upload_category"] = up_cat
            out["upload_category_source"] = up_src
            out["confidence"] = max(float(out["confidence"]), float(up_conf) * 0.9)

        mentions = _category_mentions(goal_prompt or "")
        target_phrase = _extract_target_phrase(goal_prompt or "")

        chosen_cat: Optional[str] = None
        chosen_source: Optional[str] = None
        chosen_conf: float = 0.0

        if target_phrase:
            target_mentions = _category_mentions(target_phrase)
            alt_target_mentions = [m for m in target_mentions if m[2] != upload_cat]
            if alt_target_mentions:
                chosen_cat = alt_target_mentions[-1][2]
                chosen_source = "target_phrase_mention"
                chosen_conf = 0.97
            else:
                cat, cat_source, cat_conf = self.category_classifier.classify(target_phrase, query=goal_prompt)
                if not upload_cat or cat != upload_cat:
                    chosen_cat = cat
                    chosen_source = f"target_phrase_{cat_source}"
                    chosen_conf = float(cat_conf)

        if not chosen_cat and mentions:
            alt_mentions = [m for m in mentions if m[2] != upload_cat]
            if alt_mentions:
                chosen_cat = alt_mentions[-1][2]
                chosen_source = "prompt_last_mention"
                chosen_conf = 0.93

        if not chosen_cat and text:
            cat, cat_source, cat_conf = self.category_classifier.classify(explicit_target_category or text, query=goal_prompt)
            chosen_cat = cat
            chosen_source = cat_source
            chosen_conf = float(cat_conf)

        if chosen_cat:
            out["target_category"] = chosen_cat
            out["target_category_source"] = chosen_source or "deterministic"
            out["confidence"] = max(float(out["confidence"]), chosen_conf)

        # Guardrail for prompts like "match this tshirt with pants":
        if (
            "with" in (goal_prompt or "").lower()
            and out.get("target_category")
            and upload_cat
            and out["target_category"] == upload_cat
        ):
            alt_mentions = [m for m in mentions if m[2] != upload_cat]
            if alt_mentions:
                out["target_category"] = alt_mentions[-1][2]
                out["target_category_source"] = "with_phrase_guardrail"
                out["confidence"] = max(float(out["confidence"]), 0.94)
        return out

    def _merge_intents(self, *, base: dict[str, Any], llm: dict[str, Any], goal_prompt: Optional[str]) -> dict[str, Any]:
        merged = dict(base)
        for key in ["target_category", "upload_category", "occasion", "color", "fit_type", "query_text", "desired_count"]:
            if llm.get(key):
                merged[key] = llm[key]
        if llm.get("max_price") is not None:
            merged["max_price"] = llm["max_price"]
        if merged.get("desired_count") is not None and not _has_price_context(goal_prompt or ""):
            merged["max_price"] = None
        merged["source"] = "llm"
        merged["confidence"] = max(float(base.get("confidence") or 0.0), float(llm.get("confidence") or 0.75))
        # Guardrail: preserve deterministic target for "match ... with ..." prompts if LLM collapses to upload type
        if (
            goal_prompt
            and "with" in goal_prompt.lower()
            and merged.get("upload_category")
            and merged.get("target_category") == merged.get("upload_category")
            and base.get("target_category")
            and base.get("target_category") != base.get("upload_category")
        ):
            merged["target_category"] = base.get("target_category")
            merged["target_category_source"] = base.get("target_category_source") or "deterministic_guardrail"
            merged["source"] = "deterministic_guardrail"
            merged["confidence"] = max(float(merged.get("confidence") or 0.0), float(base.get("confidence") or 0.9))
        return merged

    def _apply_clarification(self, intent: dict[str, Any]) -> dict[str, Any]:
        out = dict(intent)
        conf = float(out.get("confidence") or 0.0)
        target = _clean_text(out.get("target_category"))
        upload = _clean_text(out.get("upload_category"))
        prompt = _clean_text(out.get("raw_goal_prompt")) or ""
        query_text = _clean_text(out.get("query_text")) or ""

        needs_clarification = False
        reason = None
        question = None
        candidates: list[str] = []

        if prompt and not target:
            needs_clarification = True
            reason = "missing_target_category"
            question = f"What type of clothing do you want to match with your {upload or 'item'} (pants, shoes, outerwear, shirts, etc.)?"
        elif target == "apparel":
            needs_clarification = True
            reason = "generic_target_category"
            question = f"Which category should I match with your {upload or 'item'} (pants, shirts, shoes, outerwear, etc.)?"
        elif prompt and conf < 0.55:
            needs_clarification = True
            reason = "low_confidence_intent"
            question = "I can refine recommendations better if you specify the clothing type you want to match (for example: pants, shoes, shirt, outerwear)."
        elif prompt and "with" in prompt.lower() and target and upload and target == upload:
            needs_clarification = True
            reason = "target_matches_uploaded_item"
            question = f"Do you want another {target} or a different category to pair with your {upload}?"

        if needs_clarification:
            # Suggest likely categories from prompt mentions excluding the upload category.
            mentions = _category_mentions(prompt + " " + query_text)
            for _, _, cat in mentions:
                if cat != upload and cat not in candidates:
                    candidates.append(cat)
            if not candidates:
                candidates = ["pants", "shirts", "shoes", "outerwear"]

        out["needs_clarification"] = needs_clarification
        out["ambiguity_reason"] = reason
        out["clarification_question"] = question
        out["clarification_candidates"] = candidates[:5]
        return out

    def _llm_parse(self, *, goal_prompt: Optional[str], upload_type_hint: Optional[str]) -> Optional[dict[str, Any]]:
        if not self._client or not goal_prompt:
            return None
        try:
            parsed = self._llm_parse_structured(goal_prompt=goal_prompt, upload_type_hint=upload_type_hint)
            if not parsed:
                return None
            allowed = set(canonical_categories())
            tgt = _clean_text(parsed.get("target_category"))
            up = _clean_text(parsed.get("upload_category"))
            tgt_norm = canonicalize_category(tgt.lower()) if tgt else None
            up_norm = canonicalize_category(up.lower()) if up else None
            out = {
                "target_category": tgt_norm if tgt_norm in allowed else None,
                "upload_category": up_norm if up_norm in allowed else None,
                "occasion": _clean_text(parsed.get("occasion")),
                "color": _clean_text(parsed.get("color")),
                "fit_type": _clean_text(parsed.get("fit_type")),
                "max_price": None,
                "desired_count": None,
                "query_text": _clean_text(parsed.get("query_text")) or goal_prompt,
                "confidence": 0.75,
                "needs_clarification": bool(parsed.get("needs_clarification")) if parsed.get("needs_clarification") is not None else False,
                "clarification_question": _clean_text(parsed.get("clarification_question")),
                "clarification_candidates": [str(x).strip().lower() for x in (parsed.get("clarification_candidates") or []) if str(x).strip()][:5],
            }
            try:
                if parsed.get("max_price") is not None:
                    out["max_price"] = float(parsed.get("max_price"))
            except Exception:
                out["max_price"] = None
            try:
                if parsed.get("desired_count") is not None:
                    val = int(parsed.get("desired_count"))
                    out["desired_count"] = val if 1 <= val <= 50 else None
            except Exception:
                out["desired_count"] = None
            if out.get("desired_count") is not None and not _has_price_context(goal_prompt or ""):
                out["max_price"] = None
            try:
                if parsed.get("confidence") is not None:
                    out["confidence"] = max(0.0, min(1.0, float(parsed.get("confidence"))))
            except Exception:
                pass
            return out
        except Exception:
            return None

    def _llm_parse_structured(self, *, goal_prompt: str, upload_type_hint: Optional[str]) -> Optional[dict[str, Any]]:
        # Prefer function/tool calling (strict structured extraction) when available.
        examples_blob = "\n".join(
            [
                f"- prompt: {e['prompt']}\n  upload_type_hint: {e['upload_type_hint']}\n  output: {json.dumps(e['intent'], ensure_ascii=True)}"
                for e in _INTENT_FEW_SHOTS
            ]
        )
        system_msg = (
            "You are a fashion recommendation intent parser.\n"
            "Extract the TARGET ITEM the user wants recommended (not the uploaded item).\n"
            "For prompts like 'match this X with Y', target_category must be Y.\n"
            "Use the uploaded item hint as upload_category, not target_category.\n"
            "If the user says a bare count like '10 pants' or 'show me 8 shirts', treat that as desired_count, not max_price.\n"
            "Only set max_price when the prompt clearly mentions money or budget, such as '$90', 'under 90', 'budget 120'.\n"
            "If ambiguous, set needs_clarification=true and ask one short question.\n"
            f"Allowed canonical categories: {', '.join(canonical_categories())}.\n"
            "Return only the function call arguments."
        )
        user_msg = (
            f"Upload type hint: {upload_type_hint or ''}\n"
            f"Goal prompt: {goal_prompt}\n\n"
            "Few-shot examples:\n"
            f"{examples_blob}"
        )
        tool_schema = {
            "type": "function",
            "function": {
                "name": "parse_recommendation_intent",
                "description": "Parse a user's clothing recommendation request into structured intent.",
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "target_category": {"type": ["string", "null"]},
                        "upload_category": {"type": ["string", "null"]},
                        "occasion": {"type": ["string", "null"]},
                        "color": {"type": ["string", "null"]},
                        "fit_type": {"type": ["string", "null"]},
                        "max_price": {"type": ["number", "null"]},
                        "desired_count": {"type": ["integer", "null"]},
                        "query_text": {"type": ["string", "null"]},
                        "confidence": {"type": "number"},
                        "needs_clarification": {"type": "boolean"},
                        "clarification_question": {"type": ["string", "null"]},
                        "clarification_candidates": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": [
                        "target_category",
                        "upload_category",
                        "occasion",
                        "color",
                        "fit_type",
                        "max_price",
                        "desired_count",
                        "query_text",
                        "confidence",
                        "needs_clarification",
                        "clarification_question",
                        "clarification_candidates",
                    ],
                },
            },
        }

        # Try chat.completions tool calling first.
        try:
            if hasattr(self._client, "chat") and hasattr(self._client.chat, "completions"):
                chat = self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": user_msg},
                    ],
                    temperature=0.0,
                    tools=[tool_schema],
                    tool_choice={"type": "function", "function": {"name": "parse_recommendation_intent"}},
                )
                if chat.choices:
                    msg = chat.choices[0].message
                    tool_calls = getattr(msg, "tool_calls", None) or []
                    if tool_calls:
                        args = tool_calls[0].function.arguments
                        if isinstance(args, str) and args.strip():
                            return json.loads(args)
        except Exception:
            pass

        # Fallback to strict JSON prompt if tool calling isn't available.
        prompt = (
            f"{system_msg}\n\n"
            "Return strict JSON with keys: "
            "target_category, upload_category, occasion, color, fit_type, max_price, desired_count, query_text, confidence, "
            "needs_clarification, clarification_question, clarification_candidates.\n\n"
            f"{user_msg}"
        )
        if hasattr(self._client, "responses"):
            resp = self._client.responses.create(
                model=self.model,
                input=prompt,
                max_output_tokens=400,
            )
            text = (getattr(resp, "output_text", "") or "").strip()
        else:
            chat = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=400,
            )
            text = (chat.choices[0].message.content or "").strip() if chat.choices else ""
        if "```" in text:
            text = text.replace("```json", "").replace("```", "").strip()
        if not text:
            return None
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
