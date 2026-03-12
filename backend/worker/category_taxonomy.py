"""
Centralized fashion category taxonomy + inference helpers.

Goals:
- Canonicalize mixed source categories into consistent buckets.
- Support robust intent matching for category search/filtering.
"""

from __future__ import annotations

import re
from typing import Optional

NOISE_TOKENS = {
    "wear", "one", "piece", "all", "gender", "genders", "general", "clothing", "apparel",
}

ALIASES: dict[str, set[str]] = {
    "tshirts": {"tshirt", "t-shirt", "tee", "tees", "graphic tee", "crew tee"},
    "shirts": {"shirt", "shirts", "buttondown", "button-down", "button up", "oxford", "blouse"},
    "polos": {"polo", "polos", "polo shirt", "golf shirt"},
    "sweaters": {"sweater", "sweaters", "knit", "knitwear", "pullover", "cardigan", "jumper"},
    "hoodies": {"hoodie", "hoodies", "sweatshirt", "crewneck"},
    "jackets": {"jacket", "jackets", "bomber", "windbreaker", "blazer"},
    "blazers": {"blazer", "blazers", "sport coat", "suit jacket"},
    "coats": {"coat", "coats", "parka", "trench", "overcoat", "peacoat"},
    "vests": {"vest", "vests", "gilet", "waistcoat"},
    "suits": {"suit", "suits", "tailoring", "tuxedo"},
    "jeans": {"jean", "jeans", "denim"},
    "pants": {"pant", "pants", "trouser", "trousers", "slacks", "chino", "chinos"},
    "shorts": {"short", "shorts"},
    "skirts": {"skirt", "skirts"},
    "leggings": {"legging", "leggings", "tights"},
    "bottoms": {"bottom", "bottoms"},
    "dresses": {"dress", "dresses", "gown", "maxi dress", "mini dress"},
    "jumpsuits": {"jumpsuit", "jumpsuits", "romper", "overalls", "overall"},
    "shoes": {"shoe", "shoes", "footwear", "sneaker", "sneakers", "boot", "boots", "loafer", "loafers", "heels", "sandals", "slippers"},
    "bags": {"bag", "bags", "tote", "backpack", "crossbody", "purse", "handbag"},
    "hats": {"hat", "hats", "cap", "beanie"},
    "socks": {"sock", "socks", "hosiery"},
    "belts": {"belt", "belts"},
    "underwear": {"underwear", "briefs", "boxers", "boxer", "lingerie", "bra", "bras", "panties"},
    "activewear": {"activewear", "athleisure", "workout", "gym wear", "training wear"},
    "swimwear": {"swimwear", "swimsuit", "bikini", "one piece", "trunks", "boardshorts"},
    "loungewear": {"loungewear", "sleepwear", "pajama", "pajamas", "robe"},
    "accessories": {"accessory", "accessories", "jewelry", "scarf", "wallet", "gloves"},
    "onepieces": {"onepiece", "one piece", "onepieces", "one-piece"},
}

# Parent buckets for broad requests.
FAMILY: dict[str, set[str]] = {
    "tops": {"tshirts", "shirts", "polos", "sweaters", "hoodies", "vests"},
    "tailoring": {"blazers", "suits"},
    "outerwear": {"jackets", "coats", "blazers"},
    "bottoms": {"jeans", "pants", "shorts", "skirts", "leggings"},
    "onepieces": {"dresses", "jumpsuits"},
    "footwear": {"shoes"},
    "essentials": {"underwear", "socks", "loungewear", "activewear", "swimwear"},
}

NEGATIVE_BY_CATEGORY: dict[str, set[str]] = {
    "pants": {"short", "shorts", "skirt", "dress"},
    "jeans": {"short", "shorts", "skirt", "dress"},
}


def _normalize_tokens(text: str) -> list[str]:
    tokens = [t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if t]
    out: list[str] = []
    for t in tokens:
        if t.endswith("ies") and len(t) > 3:
            out.append(t[:-3] + "y")
        elif t.endswith("es") and len(t) > 3:
            out.append(t[:-2])
        elif t.endswith("s") and len(t) > 3:
            out.append(t[:-1])
        out.append(t)
    return list(dict.fromkeys(out))


def _token_set(text: str) -> set[str]:
    return set(_normalize_tokens(text))


def _is_tshirt_text(text: str) -> bool:
    s = (text or "").lower()
    # Strong tshirt cues first.
    return bool(
        re.search(r"\bt[\s\-]?shirt\b", s)
        or re.search(r"\btee\b", s)
        or re.search(r"\bgraphic tee\b", s)
    )


def _is_shirt_text(text: str) -> bool:
    s = (text or "").lower()
    if _is_tshirt_text(s):
        return False
    return bool(
        re.search(r"\bshirt\b", s)
        or re.search(r"\bbutton[\s\-]?down\b", s)
        or re.search(r"\boxford\b", s)
        or re.search(r"\bblouse\b", s)
    )


def canonicalize_category(term: str | None) -> Optional[str]:
    if not term:
        return None
    # Priority disambiguation for shirt vs t-shirt.
    if _is_tshirt_text(term):
        return "tshirts"
    if _is_shirt_text(term):
        return "shirts"

    tokens = _token_set(term)
    phrase = " ".join(_normalize_tokens(term))

    # Direct alias match.
    for canonical, aliases in ALIASES.items():
        if phrase in aliases or any(tok in aliases for tok in tokens):
            return canonical

    # Parent family names.
    for family_name in FAMILY:
        if family_name in tokens:
            return family_name

    return None


def infer_category(name: str | None, raw_category: str | None = None) -> str:
    # Prefer title/name signal first to avoid polluted raw category values.
    name_hit = canonicalize_category(name)
    raw_hit = canonicalize_category(raw_category)

    if name_hit:
        return name_hit
    if raw_hit:
        return raw_hit
    return "apparel"


def expand_category_terms(requested_category: str, extra_query: str | None = None) -> set[str]:
    requested = canonicalize_category(requested_category) or requested_category.strip().lower()
    terms = set(_normalize_tokens(" ".join([requested_category, extra_query or ""])))
    terms.add(requested)

    if requested in ALIASES:
        terms.update(_normalize_tokens(" ".join(ALIASES[requested])))

    if requested in FAMILY:
        children = FAMILY[requested]
        terms.update(children)
        for c in children:
            terms.update(_normalize_tokens(" ".join(ALIASES.get(c, set()))))

    return {t for t in terms if t and len(t) >= 3 and t not in NOISE_TOKENS}


def category_match(requested_category: str, row_category: str, row_name: str, extra_query: str | None = None) -> bool:
    requested = canonicalize_category(requested_category) or requested_category.strip().lower()
    row_inferred = infer_category(row_name, row_category)

    # Exact canonical match.
    if requested == row_inferred:
        return True

    # Parent family request (e.g., bottoms should match pants/jeans/shorts/etc.).
    if requested in FAMILY and row_inferred in FAMILY[requested]:
        return True

    # Token/phrase fallback for noisy category labels.
    hay = f"{row_category} {row_name}".lower()
    hay_tokens = _token_set(hay)
    for t in expand_category_terms(requested_category, extra_query):
        if t in hay_tokens:
            return True
        # phrase-safe boundary match
        if " " in t and re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", hay):
            return True
    return False


def category_exclusion(requested_category: str, row_category: str, row_name: str) -> bool:
    requested = canonicalize_category(requested_category) or requested_category.strip().lower()
    negatives = NEGATIVE_BY_CATEGORY.get(requested, set())
    if not negatives:
        return False
    hay = f"{row_category} {row_name}".lower()
    return any(n in hay for n in negatives)


def canonical_categories() -> list[str]:
    # Expose both leaf categories and broad families for UI picker breadth.
    cats = set(ALIASES.keys()) | set(FAMILY.keys()) | {"apparel"}
    return sorted(cats)


def is_family_category(category: str) -> bool:
    return category in FAMILY


def family_children(category: str) -> set[str]:
    return set(FAMILY.get(category, set()))
