"""
Confidence & Size Chart API Router

Endpoints:
    GET /api/confidence/{product_id}     Full confidence fact for a product
    GET /api/size-chart/{brand}          Brand size chart (from measurements_truth)
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["confidence"])


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class ReturnSummary(BaseModel):
    traffic_light: str           # "green" | "yellow" | "red" | "gray"
    return_score: float
    return_window_days: Optional[int]
    free_returns: bool
    final_sale: bool
    restocking_fee: float
    policy_url: Optional[str]
    badge: Optional[str]
    computed_at: Optional[str]
    expires_at: Optional[str]


class ConfidenceFact(BaseModel):
    product_id: str
    measurement_reliability: Optional[float]  # 0.0 – 1.0
    measurement_source: Optional[str]
    return_summary: Optional[ReturnSummary]
    badges: list[str] = []
    computed_at: Optional[str]
    expires_at: Optional[str]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/confidence/{product_id}", response_model=ConfidenceFact)
async def get_confidence(product_id: str, req: Request):
    """
    Fetch the confidence profile for a golden product record.

    Returns the traffic-light return score, measurement reliability,
    and user-facing badge list. These are pre-computed by `compute_confidence.py`
    and refreshed every 7 days.
    """
    supabase = req.state.supabase

    resp = supabase.table("confidence_facts") \
        .select("*") \
        .eq("product_id", product_id) \
        .limit(1).execute()

    if not resp.data:
        # Return a minimal response rather than 404, since not all products
        # may have been scored yet (e.g. new scrapes since last compute run)
        return ConfidenceFact(
            product_id=product_id,
            measurement_reliability=None,
            measurement_source=None,
            return_summary=None,
            badges=[],
            computed_at=None,
            expires_at=None,
        )

    row = resp.data[0]
    rs_raw = row.get("return_summary") or {}

    # Build badge list
    badges = []
    reliability = row.get("measurement_reliability") or 0
    if reliability >= 0.85:
        badges.append("Strong fit guidance")
    elif reliability >= 0.6:
        badges.append("Estimated fit guidance")

    tl = rs_raw.get("traffic_light", "gray")
    if tl == "green" and rs_raw.get("free_returns"):
        badges.append("Free Returns")
    if tl == "red" and rs_raw.get("final_sale"):
        badges.append("Final sale")

    return_summary = None
    if rs_raw:
        return_summary = ReturnSummary(
            traffic_light=rs_raw.get("traffic_light", "gray"),
            return_score=rs_raw.get("return_score", 0.0),
            return_window_days=rs_raw.get("return_window_days"),
            free_returns=rs_raw.get("free_returns", False),
            final_sale=rs_raw.get("final_sale", False),
            restocking_fee=rs_raw.get("restocking_fee", 0.0),
            policy_url=rs_raw.get("policy_url"),
            badge=rs_raw.get("badge"),
            computed_at=rs_raw.get("computed_at"),
            expires_at=rs_raw.get("expires_at"),
        )

    return ConfidenceFact(
        product_id=product_id,
        measurement_reliability=row.get("measurement_reliability"),
        measurement_source=row.get("measurement_source"),
        return_summary=return_summary,
        badges=badges,
        computed_at=row.get("computed_at"),
        expires_at=row.get("expires_at"),
    )


@router.get("/size-chart/{brand}", response_model=dict)
async def get_size_chart(
    brand: str,
    req: Request,
    gender: Optional[str] = Query(None, description="Filter: men | women | unisex"),
    category: Optional[str] = Query(None, description="Filter: tops | bottoms | shoes"),
):
    """
    Return the size chart for a brand from the measurements_truth table.

    Example response:
    ```json
    {
      "brand": "everlane",
      "charts": [
        {
          "category": "men_tops",
          "gender": "men",
          "region": "US",
          "size_data": { "S": { "chest_cm": 91.4, "waist_cm": 78.7 }, ... }
        }
      ]
    }
    ```
    """
    supabase = req.state.supabase

    query = supabase.table("measurements_truth") \
        .select("category, gender, region, size_data, source_url") \
        .ilike("brand", brand)  # case-insensitive brand match

    if gender:
        query = query.eq("gender", gender)
    if category:
        query = query.ilike("category", f"%{category}%")

    resp = query.execute()

    if not resp.data:
        raise HTTPException(404, f"No size chart found for brand: {brand}")

    return {
        "brand": brand.lower(),
        "charts": resp.data,
    }
