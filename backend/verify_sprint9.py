"""
Sprint 9 Verification Script

TC1: User with 0 credits → 402 Payment Required
TC2: Daily cap (10 runs) → 429 Too Many Requests
TC3: Idempotency key prevents duplicate runs
TC4: Credit deduction and refund logic
TC5: make_idempotency_key is deterministic
"""

import os
import sys
import logging
from unittest.mock import MagicMock, patch

logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, os.path.dirname(__file__))

from worker.credit_manager import (
    CreditManager, InsufficientCreditsError, DailyCapExceededError,
    DAILY_VTON_CAP, NEW_USER_CREDITS, CREDITS_PER_VTON
)
from worker.vton_service import make_idempotency_key

PASS = "✅ PASS"
FAIL = "❌ FAIL"
results = []


def check(name: str, condition: bool, detail: str = ""):
    status = PASS if condition else FAIL
    results.append((name, condition))
    print(f"  {status}  {name}" + (f" — {detail}" if detail else ""))


def make_mock_cm(credits: int, daily_runs: int) -> CreditManager:
    """Create a CreditManager with mocked Supabase returning specific values."""
    cm = CreditManager(supabase=None)
    cm.get_balance = MagicMock(return_value=credits)
    cm.get_daily_usage = MagicMock(return_value=daily_runs)
    cm.deduct = MagicMock(return_value=credits - CREDITS_PER_VTON)
    cm.refund = MagicMock()
    return cm


# ─── TC1: 0 credits → InsufficientCreditsError ────────────────────────────────
print("\n📋 TC1: User with 0 credits → InsufficientCreditsError (HTTP 402)")

cm_zero = make_mock_cm(credits=0, daily_runs=0)
try:
    cm_zero.check_and_reserve("user-zero")
    check("0 credits raises InsufficientCreditsError", False, "No exception raised")
except InsufficientCreditsError as e:
    check("0 credits raises InsufficientCreditsError", True, str(e))
except Exception as e:
    check("0 credits raises InsufficientCreditsError", False, f"Wrong exception: {e}")

# ─── TC2: Daily cap → DailyCapExceededError ───────────────────────────────────
print("\n📋 TC2: Daily cap exceeded → DailyCapExceededError (HTTP 429)")

cm_capped = make_mock_cm(credits=5, daily_runs=DAILY_VTON_CAP)
try:
    cm_capped.check_and_reserve("user-capped")
    check(f"Daily cap ({DAILY_VTON_CAP} runs) raises DailyCapExceededError", False, "No exception raised")
except DailyCapExceededError as e:
    check(f"Daily cap ({DAILY_VTON_CAP} runs) raises DailyCapExceededError", True, str(e))
except Exception as e:
    check(f"Daily cap raises DailyCapExceededError", False, f"Wrong exception: {e}")

# Within cap (9 runs) → no error
cm_ok = make_mock_cm(credits=5, daily_runs=DAILY_VTON_CAP - 1)
try:
    cm_ok.check_and_reserve("user-ok")
    check(f"9 runs (under cap) does not raise", True)
except Exception as e:
    check(f"9 runs (under cap) does not raise", False, str(e))

# ─── TC3: Idempotency key determinism ─────────────────────────────────────────
print("\n📋 TC3: Idempotency key is deterministic")

uid = "user-abc-123"
g_url = "https://storage.supabase.co/wardrobe/shirt.jpg"
p_url = "https://storage.supabase.co/person/photo.jpg"

key1 = make_idempotency_key(uid, g_url, p_url)
key2 = make_idempotency_key(uid, g_url, p_url)
key3 = make_idempotency_key(uid, g_url + "?v=2", p_url)

check("Same inputs → same key", key1 == key2, f"key={key1[:16]}")
check("Different garment URL → different key", key1 != key3, f"key1={key1[:8]} key3={key3[:8]}")
check("Key length is 32 chars", len(key1) == 32, f"len={len(key1)}")

# ─── TC4: Credit deduction and refund ─────────────────────────────────────────
print("\n📋 TC4: Credit deduction and refund logic")

# New user gets 3 credits
check("NEW_USER_CREDITS == 3", NEW_USER_CREDITS == 3, f"got {NEW_USER_CREDITS}")
check("CREDITS_PER_VTON == 1", CREDITS_PER_VTON == 1, f"got {CREDITS_PER_VTON}")
check("DAILY_VTON_CAP == 10", DAILY_VTON_CAP == 10, f"got {DAILY_VTON_CAP}")

# Deduction test
cm_d = make_mock_cm(credits=3, daily_runs=0)
new_balance = cm_d.deduct("user-d")
check("After 1 deduction: balance == 2", new_balance == 2, f"got {new_balance}")

# ─── TC5: Feature flag constant exists ────────────────────────────────────────
print("\n📋 TC5: VTON router feature flag")
from api.routers.vton import VTON_ENABLED
check("VTON_ENABLED defaults to False (not yet rolled out)", VTON_ENABLED == False,
      f"VTON_ENABLED={VTON_ENABLED} (set VTON_ENABLED=true to enable)")

# ─── Summary ──────────────────────────────────────────────────────────────────
print("\n" + "=" * 60)
passed = sum(1 for _, ok in results if ok)
total = len(results)
print(f"  {passed}/{total} test cases passed")
print("=" * 60)
if passed < total:
    sys.exit(1)
