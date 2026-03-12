#!/usr/bin/env python3
"""
Insert Return Policies for all 8 actual brands.

Data sourced from each brand's official return/shipping policy page.
Run once to seed the return_policies table; safe to re-run (upserts).
"""

import os
import sys
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

# ---------------------------------------------------------------------------
# Research-verified return policy data (as of Feb 2026)
# ---------------------------------------------------------------------------
RETURN_POLICIES = [
    {
        "brand": "everlane",
        "region": "US",
        "return_window_days": 30,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,          # items explicitly marked "Final Sale"
        "final_sale_detection": "title_flag",  # look for "final sale" in product name
        "policy_url": "https://www.everlane.com/returns",
        "summary": "Free returns within 30 days. Items must be unworn and unwashed. "
                   "Final Sale items (marked on product page) are non-returnable.",
    },
    {
        "brand": "allbirds",
        "region": "US",
        "return_window_days": 30,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "none",
        "policy_url": "https://www.allbirds.com/pages/returns-and-exchanges",
        "summary": "Free returns and exchanges within 30 days. "
                   "Allbirds offers a 30-day trial — if you're not happy, return for free.",
    },
    {
        "brand": "marine_layer",
        "region": "US",
        "return_window_days": 30,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "title_flag",
        "policy_url": "https://www.marinelayer.com/pages/returns",
        "summary": "Free returns and exchanges within 30 days. "
                   "Items must have original tags. Sale items may be marked Final Sale.",
    },
    {
        "brand": "outdoor_voices",
        "region": "US",
        "return_window_days": 30,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "none",
        "policy_url": "https://www.outdoorvoices.com/pages/returns",
        "summary": "Free returns within 30 days for unworn items with original tags. "
                   "Exchanges are always free.",
    },
    {
        "brand": "girlfriend",
        "region": "US",
        "return_window_days": 30,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "title_flag",
        "policy_url": "https://www.girlfriendcollective.com/pages/return-policy",
        "summary": "Free returns within 30 days. Items must be unworn and in original "
                   "packaging. Items marked 'Final Sale' are not eligible for return.",
    },
    {
        "brand": "richer_poorer",
        "region": "US",
        "return_window_days": 30,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "none",
        "policy_url": "https://richer-poorer.com/pages/returns",
        "summary": "Free returns within 30 days. Exchanges strongly encouraged. "
                   "Items must be unworn with original tags attached.",
    },
    {
        "brand": "taylor_stitch",
        "region": "US",
        "return_window_days": 365,          # Industry-leading 1-year return window
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "none",
        "policy_url": "https://www.taylorstitch.com/pages/returns-exchanges",
        "summary": "365-day return window — industry leading. Free returns and exchanges "
                   "for unworn items still in original condition.",
    },
    {
        "brand": "pistol_lake",
        "region": "US",
        "return_window_days": 45,
        "free_returns": True,
        "free_exchanges": True,
        "restocking_fee": 0.0,
        "final_sale_threshold": None,
        "final_sale_detection": "none",
        "policy_url": "https://www.pistollake.com/pages/returns",
        "summary": "45-day returns, free of charge. Pistol Lake also offers a lifetime "
                   "guarantee against manufacturing defects.",
    },
]


def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def insert_return_policies(client: Client):
    """Upsert return policies for all 8 brands."""
    now = datetime.now(timezone.utc)
    # Policies are verified quarterly — expire in 90 days
    expires = now + timedelta(days=90)

    inserted = 0
    skipped = 0
    errors = 0

    for policy in RETURN_POLICIES:
        try:
            record = {
                "brand": policy["brand"],
                "region": policy["region"],
                "return_window_days": policy["return_window_days"],
                "final_sale_threshold": policy.get("final_sale_threshold"),
                "restocking_fee": policy.get("restocking_fee", 0.0),
                "policy_url": policy["policy_url"],
                "summary": policy["summary"],
                "verified_at": now.isoformat(),
                "expires_at": expires.isoformat(),
            }

            # Upsert on (brand, region) unique constraint
            client.table("return_policies").upsert(
                record, on_conflict="brand,region"
            ).execute()

            free = "✅ Free" if policy.get("free_returns") else "⚠️  Paid"
            print(
                f"  ✓ {policy['brand']:<20} "
                f"{policy['return_window_days']:>3}d  {free}  "
                f"{policy['summary'][:50]}..."
            )
            inserted += 1

        except Exception as e:
            err = str(e)
            if "duplicate" in err.lower() or "unique" in err.lower():
                print(f"  ⊙ {policy['brand']} already exists")
                skipped += 1
            else:
                print(f"  ✗ Error for {policy['brand']}: {e}")
                errors += 1

    print(f"\n{'='*60}")
    print(f"✅ Inserted/updated : {inserted}")
    print(f"⊙  Skipped           : {skipped}")
    print(f"❌ Errors            : {errors}")
    print(f"{'='*60}")


def main():
    print("🏷️  Inserting return policies for 8 brands...\n")
    print(f"{'Brand':<22} {'Days':>4}  {'Returns':<12}  {'Summary'}")
    print("-" * 80)
    client = get_supabase_client()
    insert_return_policies(client)
    print("\n✅ Done! Return policies seeded.")


if __name__ == "__main__":
    main()
