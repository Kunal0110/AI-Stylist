"""
Sprint 10: Rate Limiting Middleware

Applies per-user (authenticated) and per-IP (anonymous) rate limits.
Primary backend: Redis fixed-window counters (multi-instance safe).
Fallback backend: in-process counters.
"""

import time
import logging
import os
from collections import defaultdict, deque
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from redis import Redis

logger = logging.getLogger(__name__)

# ─── Route-specific limits (requests per window_seconds) ─────────────────────
RATE_LIMITS = {
    "/api/search":  {"limit": 30,  "window": 60},
    "/api/vton":    {"limit": 10,  "window": 60},
    "/api/wardrobe": {"limit": 60, "window": 60},
    "default":      {"limit": 100, "window": 60},
}
UPLOAD_MAX_MB = int(os.getenv("UPLOAD_MAX_MB", "10"))
UPLOAD_MAX_BYTES = UPLOAD_MAX_MB * 1024 * 1024


class RateLimiter:
    """Rate limiter backed by Redis fixed windows with in-memory fallback."""

    def __init__(self):
        redis_url = os.getenv("REDIS_URL")
        self._redis = None
        if redis_url:
            try:
                self._redis = Redis.from_url(redis_url, decode_responses=True)
                self._redis.ping()
                logger.info("Rate limiter using Redis backend")
            except Exception as e:
                logger.warning(f"Redis unavailable for rate limiter, using in-memory fallback: {e}")
                self._redis = None
        # In-memory fallback key → deque of request timestamps
        self._windows: dict[str, deque] = defaultdict(deque)

    def is_allowed(self, key: str, limit: int, window: int) -> tuple[bool, int]:
        """
        Check if request is within rate limit.
        Returns (allowed: bool, retry_after_seconds: int).
        """
        now = int(time.time())
        if self._redis is not None:
            # Fixed window key per bucket.
            bucket = now // window
            redis_key = f"rl:{key}:{bucket}"
            try:
                count = self._redis.incr(redis_key)
                if count == 1:
                    self._redis.expire(redis_key, window + 2)
                if count > limit:
                    retry_after = (bucket + 1) * window - now
                    return False, max(1, retry_after)
                return True, 0
            except Exception as e:
                logger.warning(f"Redis rate limit check failed, falling back to memory: {e}")

        # Fallback sliding window in-memory.
        q = self._windows[key]
        now_f = float(now)
        while q and q[0] < now_f - window:
            q.popleft()
        count = len(q)
        if count >= limit:
            retry_after = int(window - (now_f - q[0])) + 1
            return False, max(1, retry_after)
        q.append(now_f)
        return True, 0


_limiter = RateLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware that enforces per-endpoint rate limits."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip rate limiting for health checks and static paths
        path = request.url.path
        if request.method == "OPTIONS":
            return await call_next(request)
        if path in ("/health", "/docs", "/openapi.json", "/redoc"):
            return await call_next(request)

        # Upload-size guardrail (fast fail before body is fully processed).
        if path.startswith("/api/wardrobe/upload"):
            try:
                content_len = int(request.headers.get("content-length") or "0")
            except Exception:
                content_len = 0
            if content_len and content_len > UPLOAD_MAX_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"Upload too large. Max size is {UPLOAD_MAX_MB}MB."},
                )

        # Build rate limit key: user_id (authenticated) or IP (anonymous)
        user_id = self._get_user_id(request)
        key_prefix = user_id or request.client.host or "anon"

        # Pick the rate limit config for this route prefix
        config = RATE_LIMITS["default"]
        for prefix, cfg in RATE_LIMITS.items():
            if prefix != "default" and path.startswith(prefix):
                config = cfg
                break

        rate_key = f"{key_prefix}:{path.split('/')[2] if path.count('/') >= 2 else 'root'}"
        allowed, retry_after = _limiter.is_allowed(rate_key, config["limit"], config["window"])

        if not allowed:
            logger.warning(f"Rate limit exceeded: key={rate_key} limit={config['limit']}/min")
            return JSONResponse(
                status_code=429,
                content={
                    "detail": f"Rate limit exceeded. Retry after {retry_after} seconds.",
                    "retry_after": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )

        response = await call_next(request)

        # Add rate limit headers
        response.headers["X-RateLimit-Limit"] = str(config["limit"])
        response.headers["X-RateLimit-Window"] = str(config["window"])

        return response

    def _get_user_id(self, request: Request) -> str | None:
        """Extract user_id from request state (set by auth middleware)."""
        try:
            user = getattr(request.state, "user", None)
            if user and user.get("id"):
                return user["id"]
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                token = auth_header.split(" ", 1)[1].strip()
                supabase = getattr(request.state, "supabase", None)
                if token and supabase is not None:
                    u = supabase.auth.get_user(token)
                    if getattr(u, "user", None):
                        return u.user.id
            return None
        except Exception:
            return None
