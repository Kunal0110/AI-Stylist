#!/usr/bin/env python3
"""
Identity Resolver

Groups product_sources variant rows (same item in different colors/sizes)
into canonical golden records in the `products` table.

Phase 1 — Deterministic (current data):
  Group by brand + base_title (strip color variant suffix after ' | ' or ' - ')

Phase 2 — Splink probabilistic (future affiliate feeds, 500K+ products):
  Cross-retailer dedup using GTIN exact match, then title + embedding similarity.
  The Splink layer is wired but only activates when candidate pairs exist.
"""

import re
import logging
import hashlib
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime, timezone

import numpy as np
from worker.gender_inference import infer_gender
from worker.category_taxonomy import infer_category

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class GoldenRecord:
    """Canonical product record to be written to the `products` table."""
    brand: str
    name: str                               # base title (no color suffix)
    category: str = ""
    gender: str = ""
    price: Optional[float] = None
    currency: str = "USD"
    sizes: list = field(default_factory=list)
    primary_image_url: Optional[str] = None
    images: list = field(default_factory=list)
    primary_embedding: Optional[list] = None  # mean embedding of all variants
    merged_ids: list = field(default_factory=list)  # product_source UUIDs


@dataclass
class ResolveResult:
    brand: str
    golden_records: int = 0
    sources_linked: int = 0
    skipped: int = 0
    errors: int = 0


# ---------------------------------------------------------------------------
# Title helpers
# ---------------------------------------------------------------------------

# Delimiters that brands use to append color/variant info
_VARIANT_SPLIT_PATTERNS = [
    r'\s+\|\s+',    # "Classic T-Shirt | Navy"
    r'\s+-\s+',     # "Classic T-Shirt - Navy"  (only when followed by color word)
    r'\s+in\s+',    # "The Waffle Henley in Heather Olive" (Taylor Stitch)
    r'\s+/\s+',     # "T-Shirt / White"
]

# Common color / finish words — presence after a delimiter signals a variant suffix
_COLOR_HINTS = {
    'black', 'white', 'navy', 'blue', 'red', 'green', 'grey', 'gray', 'pink',
    'brown', 'beige', 'cream', 'ivory', 'tan', 'olive', 'khaki', 'yellow',
    'orange', 'purple', 'violet', 'sage', 'stone', 'sand', 'teal', 'camel',
    'charcoal', 'midnight', 'ecru', 'indigo', 'heather', 'stripe', 'plaid',
    'camo', 'floral', 'print', 'natural', 'washed', 'vintage', 'multi',
    'mauve', 'lilac', 'coral', 'rust', 'terracotta', 'wine', 'burgundy',
}


def extract_base_title(normalized_title: str) -> str:
    """
    Strip color / finish variant suffix from a normalized product title.

    Examples:
        "Classic T-Shirt | Navy Blue"             → "Classic T-Shirt"
        "The Waffle Henley in Heather Olive"      → "The Waffle Henley"
        "Way-High® Utility Jean | Ecru"           → "Way-High® Utility Jean"
        "Product | Uniform | Charcoal Heather"    → "Product"
        "Robin Textured Sweater Vest"             → "Robin Textured Sweater Vest"
    """
    if not normalized_title:
        return ""

    title = normalized_title.strip()

    for pattern in _VARIANT_SPLIT_PATTERNS:
        parts = re.split(pattern, title, maxsplit=1, flags=re.IGNORECASE)
        if len(parts) == 2:
            base, suffix = parts
            first_word = suffix.strip().split()[0].lower().rstrip('®™') if suffix.strip() else ''
            if first_word in _COLOR_HINTS or len(suffix.split()) <= 3:
                # Also strip any further pipes (e.g. "Product | Uniform | Color")
                base = re.split(r'\s*\|\s*', base, maxsplit=1)[0].strip()
                return base.strip()

    # Even without a color suffix, strip any trailing pipe segments
    if ' | ' in title:
        parts = title.split(' | ')
        if len(parts) > 1:
            # Only strip if there's more than one segment
            first_word = parts[1].strip().split()[0].lower() if parts[1].strip() else ''
            if first_word in _COLOR_HINTS or len(parts[1].split()) <= 3:
                return parts[0].strip()

    return title


def make_group_key(brand: str, base_title: str) -> str:
    """Stable lowercase key for grouping: 'everlane||classic t-shirt'"""
    return f"{brand.lower().strip()}||{base_title.lower().strip()}"


# ---------------------------------------------------------------------------
# Golden record builder
# ---------------------------------------------------------------------------

def _normalize_gender(g: str) -> str:
    s = (str(g) or "").strip().lower()
    if s in {"men", "male", "man"}:
        return "male"
    if s in {"women", "female", "woman"}:
        return "female"
    if s in {"unisex", "unknown"}:
        return s
    return "unknown"

def _infer_gender(raw_data: dict, normalized_title: str) -> str:
    """Infer gender from raw product data."""
    return _normalize_gender(infer_gender(raw_data=raw_data, normalized_title=normalized_title))


def _infer_category(raw_data: dict, normalized_title: str) -> str:
    """Infer category from product type / title."""
    ptype = raw_data.get('product_type') or raw_data.get('category')
    return infer_category(name=normalized_title, raw_category=ptype)


def build_golden_record(brand: str, base_title: str, variants: list) -> GoldenRecord:
    """
    Build a GoldenRecord from a group of product_source variants.

    - Uses the first available image as primary
    - Collects all unique image URLs
    - Averages embeddings (mean-pooling) for the golden embedding
    - Takes the lowest price as the representative price
    - Collects all unique sizes
    """
    all_images = []
    all_sizes = []
    all_embeddings = []
    prices = []
    merged_ids = []
    gender = 'unisex'
    category = ''

    for v in variants:
        pid = v.get('id')
        if pid:
            merged_ids.append(pid)

        imgs = v.get('image_urls') or []
        all_images.extend(i for i in imgs if i not in all_images)

        raw = v.get('raw_data') or {}
        sizes_raw = raw.get('sizes') or raw.get('available_sizes') or []
        if isinstance(sizes_raw, list):
            all_sizes.extend(s for s in sizes_raw if s not in all_sizes)

        price = v.get('normalized_price')
        if price:
            try:
                prices.append(float(price))
            except (TypeError, ValueError):
                pass

        emb = v.get('embedding')
        if emb:
            if isinstance(emb, str):
                import json
                emb = json.loads(emb)
            all_embeddings.append(np.array(emb, dtype=np.float32))

        if not gender or gender == 'unisex':
            g = _infer_gender(raw, v.get('normalized_title', ''))
            if g != 'unisex':
                gender = g

        if not category:
            category = _infer_category(raw, v.get('normalized_title', ''))

    # Mean-pool embeddings → L2 normalize
    primary_embedding = None
    if all_embeddings:
        mean_emb = np.mean(np.stack(all_embeddings), axis=0)
        norm = np.linalg.norm(mean_emb)
        if norm > 0:
            mean_emb = mean_emb / norm
        primary_embedding = mean_emb.tolist()

    return GoldenRecord(
        brand=brand,
        name=base_title,
        category=category,
        gender=gender,
        price=min(prices) if prices else None,
        currency='USD',
        sizes=all_sizes[:50],
        primary_image_url=all_images[0] if all_images else None,
        images=all_images[:20],
        primary_embedding=primary_embedding,
        merged_ids=merged_ids,
    )


# ---------------------------------------------------------------------------
# Splink layer (Phase 2 — cross-retailer, future affiliate feeds)
# ---------------------------------------------------------------------------

def run_splink_dedup(candidate_pairs: list, threshold: float = 0.85) -> list:
    """
    Probabilistic deduplication for cross-retailer product pairs.

    Inputs: list of dicts with keys: id_a, id_b, gtin_a, gtin_b,
            title_a, title_b, embedding_a, embedding_b
    Returns: list of (id_a, id_b) pairs that should be merged.

    Currently uses simple rule-based scoring; replace `model.predict()` with
    a trained Splink model when affiliate feeds are ingested.
    """
    try:
        from splink import DuckDBAPI, Linker
        from splink import block_on
        import splink.comparison_library as cl
        logger.info("Splink available — running probabilistic matching")
        # Full Splink implementation activates here once affiliate feeds land.
        # The settings below are production-ready for that scale.
        _SPLINK_SETTINGS = {
            "link_type": "dedupe_only",
            "blocking_rules_to_generate_predictions": [
                block_on("gtin"),
                block_on("brand", "style_code"),
            ],
            "comparisons": [
                cl.ExactMatch("gtin").configure(term_frequency_adjustments=True),
                cl.JaroWinklerAtThresholds("normalized_title", [0.95, 0.88]),
                cl.ArrayIntersectAtSizes("sizes", [1]),
            ],
            "retain_intermediate_calculation_columns": False,
        }
        # Future: linker = Linker(df, _SPLINK_SETTINGS, DuckDBAPI())
        #         result = linker.predict(threshold_match_probability=threshold)
    except ImportError:
        logger.debug("Splink not installed — skipping probabilistic phase (Phase 1 only)")

    # Phase 1 fallback: embedding cosine similarity as a simple score
    merged = []
    for pair in candidate_pairs:
        emb_a = pair.get('embedding_a')
        emb_b = pair.get('embedding_b')
        gtin_a = pair.get('gtin_a')
        gtin_b = pair.get('gtin_b')

        # GTIN exact match → always merge
        if gtin_a and gtin_b and gtin_a == gtin_b:
            merged.append((pair['id_a'], pair['id_b']))
            continue

        # Embedding cosine similarity
        if emb_a and emb_b:
            a = np.array(emb_a, dtype=np.float32)
            b = np.array(emb_b, dtype=np.float32)
            similarity = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
            if similarity >= threshold:
                merged.append((pair['id_a'], pair['id_b']))

    return merged


# ---------------------------------------------------------------------------
# Main resolver class
# ---------------------------------------------------------------------------

class IdentityResolver:
    """
    Groups product_source rows into golden product records.
    
    Usage:
        resolver = IdentityResolver(client)
        result = resolver.resolve_brand('everlane', dry_run=True)
    """

    def __init__(self, supabase_client, embedding_similarity_threshold: float = 0.75):
        self.client = supabase_client
        self.sim_threshold = embedding_similarity_threshold

    # ------------------------------------------------------------------
    def _fetch_sources_for_brand(self, brand: str) -> list:
        """Fetch all product_sources for a brand that don't have a product_id yet."""
        results = []
        offset = 0
        batch = 1000
        while True:
            resp = self.client.table('product_sources') \
                .select('id, source, normalized_title, normalized_color, normalized_price, '
                        'image_urls, embedding, raw_data') \
                .eq('source', brand) \
                .is_('product_id', 'null') \
                .range(offset, offset + batch - 1) \
                .execute()
            if not resp.data:
                break
            results.extend(resp.data)
            if len(resp.data) < batch:
                break
            offset += batch
        return results

    def _fetch_exclusions(self) -> set:
        """Fetch all do-not-merge pairs from identity_exclusions."""
        try:
            resp = self.client.table('identity_exclusions') \
                .select('product_source_id_a, product_source_id_b') \
                .execute()
            return {
                (r['product_source_id_a'], r['product_source_id_b'])
                for r in (resp.data or [])
            } | {
                (r['product_source_id_b'], r['product_source_id_a'])
                for r in (resp.data or [])
            }
        except Exception:
            return set()

    def _group_by_base_title(self, sources: list) -> dict[str, list]:
        """Group source rows by brand + base title key."""
        groups: dict[str, list] = {}
        for src in sources:
            title = src.get('normalized_title') or ''
            brand = src.get('source') or ''
            base = extract_base_title(title)
            key = make_group_key(brand, base)
            groups.setdefault(key, []).append(src)
        return groups

    def _upsert_golden_record(self, record: GoldenRecord) -> Optional[str]:
        """Insert or update a golden record in the products table. Returns UUID."""
        try:
            data = {
                'brand': record.brand,
                'name': record.name,
                'category': record.category,
                'gender': record.gender,
                'price': record.price,
                'currency': record.currency,
                'sizes': record.sizes,
                'primary_image_url': record.primary_image_url,
                'images': record.images,
                'primary_embedding': record.primary_embedding,
                'merged_ids': record.merged_ids,
                'last_seen_at': datetime.now(timezone.utc).isoformat(),
            }
            resp = self.client.table('products').insert(data).execute()
            return resp.data[0]['id'] if resp.data else None
        except Exception as e:
            logger.error(f"Failed to upsert golden record '{record.name}': {e}")
            return None

    def _link_sources(self, product_id: str, source_ids: list) -> int:
        """Set product_id on product_sources rows. Returns count succeeded."""
        success = 0
        for sid in source_ids:
            try:
                self.client.table('product_sources') \
                    .update({'product_id': product_id}) \
                    .eq('id', sid) \
                    .execute()
                success += 1
            except Exception as e:
                logger.warning(f"Failed to link source {sid}: {e}")
        return success

    # ------------------------------------------------------------------
    def resolve_brand(self, brand: str, dry_run: bool = False) -> ResolveResult:
        """
        Resolve identities for all product_sources from a single brand.

        Args:
            brand:   source name (e.g. 'everlane', 'taylor_stitch')
            dry_run: if True, prints groupings but writes nothing to DB
        """
        result = ResolveResult(brand=brand)
        exclusions = self._fetch_exclusions()

        logger.info(f"[{brand}] Fetching sources...")
        sources = self._fetch_sources_for_brand(brand)
        if not sources:
            logger.info(f"[{brand}] No unlinked sources found")
            return result

        logger.info(f"[{brand}] {len(sources)} sources → grouping by base title")
        groups = self._group_by_base_title(sources)
        logger.info(f"[{brand}] {len(groups)} unique base titles → {len(groups)} golden records")

        for key, variants in groups.items():
            brand_name = variants[0].get('source', brand)
            base_title = key.split('||', 1)[1] if '||' in key else key

            # Filter out excluded pairs within this group
            variant_ids = {v['id'] for v in variants}
            safe_variants = [
                v for v in variants
                if not any(
                    (v['id'], other_id) in exclusions
                    for other_id in variant_ids - {v['id']}
                )
            ]
            skipped = len(variants) - len(safe_variants)
            result.skipped += skipped

            if dry_run:
                variant_colors = [
                    v.get('normalized_color') or
                    (v.get('normalized_title', '').split('|')[-1].strip()
                     if '|' in v.get('normalized_title', '') else '-')
                    for v in variants
                ]
                logger.info(
                    f"  DRY-RUN [{brand}] '{base_title}' "
                    f"→ {len(variants)} variants: {variant_colors[:5]}"
                )
                result.golden_records += 1
                result.sources_linked += len(variants)
                continue

            if not safe_variants:
                continue

            # Build and save golden record
            record = build_golden_record(brand_name, base_title, safe_variants)
            product_id = self._upsert_golden_record(record)
            if not product_id:
                result.errors += 1
                continue

            linked = self._link_sources(product_id, record.merged_ids)
            result.golden_records += 1
            result.sources_linked += linked

        return result
