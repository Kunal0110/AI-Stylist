"""
Return Policy Scorer

Calculates a per-product return risk score and traffic-light label
based on brand return policy data.

Traffic light logic:
  🟢 green   — Free returns, 30+ day window, not final sale
  🟡 yellow  — Paid returns / short window / policy unknown
  🔴 red     — Final sale (no returns)
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Return score dataclass
# ---------------------------------------------------------------------------

@dataclass
class ReturnScore:
    traffic_light: str           # "green" | "yellow" | "red" | "gray"
    return_score: float          # 0.0 – 1.0
    return_window_days: Optional[int]
    free_returns: bool
    final_sale: bool
    restocking_fee: float
    policy_url: Optional[str]
    badge: Optional[str]         # User-facing badge text
    computed_at: str
    expires_at: Optional[str]

    def to_dict(self) -> dict:
        return {
            "traffic_light": self.traffic_light,
            "return_score": round(self.return_score, 3),
            "return_window_days": self.return_window_days,
            "free_returns": self.free_returns,
            "final_sale": self.final_sale,
            "restocking_fee": self.restocking_fee,
            "policy_url": self.policy_url,
            "badge": self.badge,
            "computed_at": self.computed_at,
            "expires_at": self.expires_at,
        }


# ---------------------------------------------------------------------------
# Final sale detection helpers
# ---------------------------------------------------------------------------

_FINAL_SALE_PHRASES = {
    "final sale", "final-sale", "no returns", "non-returnable",
    "all sales final", "sale final", "cannot be returned",
}


def is_final_sale(product_name: str, raw_data: Optional[dict] = None) -> bool:
    """
    Detect if a product is a final-sale item from its title or raw data.

    Checks:
    1. Product name contains a known final-sale phrase
    2. raw_data has an explicit `final_sale` boolean flag
    3. raw_data tags include "final-sale"
    """
    if not product_name:
        return False

    name_lower = product_name.lower()
    if any(phrase in name_lower for phrase in _FINAL_SALE_PHRASES):
        return True

    if raw_data:
        # Explicit boolean flag (some Shopify stores expose this)
        if raw_data.get("final_sale") is True:
            return True
        if raw_data.get("is_final_sale") is True:
            return True
        # Tags array
        tags = raw_data.get("tags") or []
        if isinstance(tags, list):
            tag_lower = {t.lower() for t in tags}
            if "final-sale" in tag_lower or "final sale" in tag_lower:
                return True
        # Metafields
        metafields = raw_data.get("metafields") or {}
        if isinstance(metafields, dict):
            if metafields.get("final_sale") in (True, "true", "1", 1):
                return True

    return False


# ---------------------------------------------------------------------------
# Scorer
# ---------------------------------------------------------------------------

class ReturnPolicyScorer:
    """
    Score products using an associated brand return policy.

    Usage:
        scorer = ReturnPolicyScorer()
        score = scorer.score_product(product_name, policy_row, raw_data)
    """

    def score_product(
        self,
        product_name: str,
        policy: Optional[dict],
        raw_data: Optional[dict] = None,
    ) -> ReturnScore:
        """
        Calculate a return score for a single product.

        Args:
            product_name: Canonical product name (from products table)
            policy:       Row from return_policies table (or None if not found)
            raw_data:     Optional raw product_source data for extra signal
        """
        now = datetime.now(timezone.utc).isoformat()

        # ── No policy data ───────────────────────────────────────────────────
        if not policy:
            return ReturnScore(
                traffic_light="gray",
                return_score=0.0,
                return_window_days=None,
                free_returns=False,
                final_sale=False,
                restocking_fee=0.0,
                policy_url=None,
                badge=None,
                computed_at=now,
                expires_at=None,
            )

        # ── Expired policy → degrade scores ─────────────────────────────────
        expires_at_str = policy.get("expires_at")
        policy_expired = False
        if expires_at_str:
            try:
                exp = datetime.fromisoformat(expires_at_str.replace("Z", "+00:00"))
                if exp < datetime.now(timezone.utc):
                    policy_expired = True
                    logger.warning(f"Policy for {policy.get('brand')} has expired")
            except (ValueError, TypeError):
                pass

        window = policy.get("return_window_days") or 0
        restocking = float(policy.get("restocking_fee") or 0.0)
        policy_url = policy.get("policy_url")
        expires_at = policy.get("expires_at")

        # ── Final sale detection ─────────────────────────────────────────────
        final_sale_flag = is_final_sale(product_name, raw_data)

        if final_sale_flag:
            return ReturnScore(
                traffic_light="red",
                return_score=0.0,
                return_window_days=window,
                free_returns=False,
                final_sale=True,
                restocking_fee=restocking,
                policy_url=policy_url,
                badge="⚠️ Final Sale",
                computed_at=now,
                expires_at=expires_at,
            )

        # ── Score based on window length and return cost ─────────────────────
        if policy_expired:
            # Degraded: we know the policy existed but can't confirm it's current
            return ReturnScore(
                traffic_light="yellow",
                return_score=0.4,
                return_window_days=window,
                free_returns=restocking == 0,
                final_sale=False,
                restocking_fee=restocking,
                policy_url=policy_url,
                badge="⚠️ Policy Unverified",
                computed_at=now,
                expires_at=expires_at,
            )

        # Compute score
        if restocking > 0:
            # Restocking fee → punish
            score = 0.3
            light = "yellow"
            badge = f"${restocking:.0f} Restocking Fee"
        elif window >= 365:
            # Exceptional (Taylor Stitch)
            score = 1.0
            light = "green"
            badge = "🏆 365-Day Returns"
        elif window >= 60:
            score = 1.0
            light = "green"
            badge = "✅ Free Returns"
        elif window >= 30:
            score = 0.85
            light = "green"
            badge = "✅ Free Returns"
        elif window >= 14:
            score = 0.55
            light = "yellow"
            badge = f"↩️ {window}-Day Returns"
        elif window > 0:
            score = 0.35
            light = "yellow"
            badge = f"↩️ {window}-Day Returns"
        else:
            score = 0.0
            light = "red"
            badge = "❌ No Returns"

        return ReturnScore(
            traffic_light=light,
            return_score=score,
            return_window_days=window,
            free_returns=(restocking == 0 and window > 0),
            final_sale=False,
            restocking_fee=restocking,
            policy_url=policy_url,
            badge=badge,
            computed_at=now,
            expires_at=expires_at,
        )


# ---------------------------------------------------------------------------
# Measurement confidence helper
# ---------------------------------------------------------------------------

def compute_measurement_reliability(brand: str, category: str, measurements_brands: set) -> tuple[float, str]:
    """
    Calculate measurement_reliability (0–1) from measurements_truth table.

    Args:
        brand:               Product brand (lowercase)
        category:            Product category
        measurements_brands: Set of brand names that have size chart data

    Returns: (reliability_score, source_description)
    - 0.9 → direct brand size chart (gold standard)
    - 0.7 → footwear (standard shoe sizing, highly reliable)
    - 0.4 → no data available
    """
    if brand.lower() in measurements_brands:
        return 0.9, "brand_size_chart"

    # Footwear uses standardised sizing — reasonably reliable even without chart
    if category in ("footwear", "shoes"):
        return 0.7, "standard_shoe_sizing"

    return 0.4, "inferred"
