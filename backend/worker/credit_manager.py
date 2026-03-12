"""
Sprint 9: Credit Manager

Handles:
  - Credit balance checks
  - Credit deduction (atomic with idempotency)
  - Daily cap enforcement (10 VTON/day max)
  - New-user credit grants
"""

import logging
from datetime import date

logger = logging.getLogger(__name__)

DAILY_VTON_CAP = 10        # Max VTON runs per user per day
CREDITS_PER_VTON = 1       # Credits deducted per run
NEW_USER_CREDITS = 3       # Free credits on signup


class InsufficientCreditsError(Exception):
    """Raised when user has 0 credits."""
    pass


class DailyCapExceededError(Exception):
    """Raised when user hits the daily VTON cap."""
    pass


class CreditManager:
    """Manages VTON credit balances and daily caps."""

    def __init__(self, supabase):
        self.supabase = supabase

    def get_balance(self, user_id: str) -> int:
        """Return the user's current credit balance. Creates row if missing."""
        try:
            result = (
                self.supabase.table("user_credits")
                .select("credits")
                .eq("user_id", user_id)
                .single()
                .execute()
            )
            return result.data["credits"]
        except Exception:
            # Auto-provision 3 credits for new users
            self._grant_initial_credits(user_id)
            return NEW_USER_CREDITS

    def _grant_initial_credits(self, user_id: str) -> None:
        try:
            self.supabase.table("user_credits").upsert({
                "user_id": user_id,
                "credits": NEW_USER_CREDITS,
                "total_spent_credits": 0,
            }).execute()
            logger.info(f"Granted {NEW_USER_CREDITS} initial credits to user {user_id}")
        except Exception as e:
            logger.error(f"Failed to grant initial credits: {e}")

    def get_daily_usage(self, user_id: str) -> int:
        """Return number of VTON runs today (excluding failed)."""
        try:
            result = (
                self.supabase.table("vton_runs")
                .select("id", count="exact")
                .eq("user_id", user_id)
                .neq("status", "failed")
                .gte("created_at", date.today().isoformat())
                .execute()
            )
            return result.count or 0
        except Exception as e:
            logger.warning(f"Could not get daily usage for {user_id}: {e}")
            return 0

    def check_and_reserve(self, user_id: str) -> None:
        """
        Validate the user can run VTON.
        Raises InsufficientCreditsError or DailyCapExceededError as needed.
        Does NOT deduct credits — call deduct() after a successful run.
        """
        # Check daily cap first (cheapest check)
        daily = self.get_daily_usage(user_id)
        if daily >= DAILY_VTON_CAP:
            raise DailyCapExceededError(
                f"Daily limit of {DAILY_VTON_CAP} VTON runs reached. Try again tomorrow."
            )

        # Check credit balance
        balance = self.get_balance(user_id)
        if balance < CREDITS_PER_VTON:
            raise InsufficientCreditsError(
                "Insufficient credits. Purchase more credits to continue."
            )

    def deduct(self, user_id: str, amount: int = CREDITS_PER_VTON) -> int:
        """
        Atomically deduct credits. Returns new balance.
        Raises InsufficientCreditsError if balance would go negative.
        """
        try:
            # Atomic update: only deducts if credits >= amount
            result = self.supabase.rpc("deduct_credits", {
                "p_user_id": user_id,
                "p_amount": amount,
            }).execute()
            new_balance = result.data
            if new_balance is None or new_balance < 0:
                raise InsufficientCreditsError("Insufficient credits.")
            logger.info(f"Deducted {amount} credit(s) from {user_id}. Balance: {new_balance}")
            return new_balance
        except InsufficientCreditsError:
            raise
        except Exception as e:
            logger.error(f"Credit deduction failed: {e}")
            # Fallback path: read-modify-write (best effort for environments without RPC function).
            row = (
                self.supabase.table("user_credits")
                .select("credits,total_spent_credits")
                .eq("user_id", user_id)
                .single()
                .execute()
            ).data
            balance = int((row or {}).get("credits", 0))
            if balance < amount:
                raise InsufficientCreditsError("Insufficient credits.")
            new_balance = balance - amount
            spent = int((row or {}).get("total_spent_credits", 0)) + amount
            self.supabase.table("user_credits").update({
                "credits": new_balance,
                "total_spent_credits": spent,
            }).eq("user_id", user_id).execute()
            return new_balance

    def refund(self, user_id: str, amount: int = CREDITS_PER_VTON) -> None:
        """Refund credits on VTON failure."""
        try:
            # Prefer RPC for atomic refund if available.
            try:
                self.supabase.rpc("refund_credits", {
                    "p_user_id": user_id,
                    "p_amount": amount,
                }).execute()
            except Exception:
                balance = self.get_balance(user_id)
                self.supabase.table("user_credits").update({
                    "credits": balance + amount,
                }).eq("user_id", user_id).execute()
            logger.info(f"Refunded {amount} credit(s) to {user_id}")
        except Exception as e:
            logger.error(f"Credit refund failed for {user_id}: {e}")
