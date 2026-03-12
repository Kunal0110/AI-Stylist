"""
Shared gender inference utilities.

Used by scrapers, identity resolution, and backfill scripts to keep
`products.gender` consistent across the pipeline.
"""

from __future__ import annotations

import re
from typing import Any


WOMEN_HINTS = {
    "women", "woman", "womens", "female", "ladies", "lady", "girl", "girls",
}
MEN_HINTS = {
    "men", "man", "mens", "male", "gent", "gents", "boys", "boy",
}
UNISEX_HINTS = {"unisex", "all gender", "all-gender", "all genders"}
WOMEN_PHRASE_PATTERNS = [
    r"\bhigh[\s-]?rise\b",
    r"\bsports?\s+bra\b",
    r"\bbralette\b",
    r"\bskirt\b",
    r"\bdress\b",
    r"\bmini\s+dress\b",
    r"\bmidi\s+dress\b",
    r"\bmaxi\s+dress\b",
    r"\bbike\s+shorts?\b",
    r"\bcapri\b",
]
MEN_PHRASE_PATTERNS = [
    r"\bboxer\b",
    r"\bboxer\s+brief\b",
    r"\bbriefs?\b",
    r"\btrunks?\b",
]

BRAND_GENDER_DEFAULTS = {
    "taylor_stitch": "men",
    "taylor stitch": "men",
    "girlfriend": "women",
    "girlfriend_collective": "women",
    "girlfriend collective": "women",
    "pistol_lake": "men",
    "pistol lake": "men",
}

def _tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if t}


def infer_gender(
    raw_data: dict[str, Any] | None = None,
    normalized_title: str | None = None,
    canonical_url: str | None = None,
    source: str | None = None,
) -> str:
    """
    Returns one of: `men`, `women`, `unisex`.
    """
    raw_data = raw_data or {}
    text_chunks: list[str] = []

    # Structured fields first (highest confidence).
    for key in ("gender", "target_gender", "audience"):
        val = raw_data.get(key)
        if isinstance(val, str) and val.strip():
            text_chunks.append(val)

    # Shopify metadata tags and fields.
    md = raw_data.get("_shopify_metadata") or {}
    tags = md.get("tags") if isinstance(md, dict) else None
    if isinstance(tags, list):
        text_chunks.extend(str(t) for t in tags)
    elif isinstance(tags, str):
        text_chunks.append(tags)

    for key in ("category", "product_type", "name", "title", "description"):
        val = raw_data.get(key)
        if isinstance(val, str) and val.strip():
            text_chunks.append(val)

    if normalized_title:
        text_chunks.append(normalized_title)
    if canonical_url:
        text_chunks.append(canonical_url)
    if source:
        text_chunks.append(source)

    tokens = _tokenize(" ".join(text_chunks))

    if tokens & UNISEX_HINTS:
        return "unisex"
    if tokens & WOMEN_HINTS and not (tokens & MEN_HINTS):
        return "women"
    if tokens & MEN_HINTS and not (tokens & WOMEN_HINTS):
        return "men"

    # URL/path fallback patterns.
    blob = " ".join(text_chunks).lower()
    women_phrase_hit = any(re.search(pat, blob) for pat in WOMEN_PHRASE_PATTERNS)
    men_phrase_hit = any(re.search(pat, blob) for pat in MEN_PHRASE_PATTERNS)
    if women_phrase_hit and not men_phrase_hit:
        return "women"
    if men_phrase_hit and not women_phrase_hit:
        return "men"
    if re.search(r"\b(women|woman|womens|ladies|female)\b|/women|/woman|/ladies|/w-", blob):
        return "women"
    if re.search(r"\b(men|man|mens|male)\b|/men|/man|/m-", blob):
        return "men"

    # Brand defaults fallback.
    if source:
        src = source.strip().lower()
        if src in BRAND_GENDER_DEFAULTS:
            return BRAND_GENDER_DEFAULTS[src]

    return "unisex"
