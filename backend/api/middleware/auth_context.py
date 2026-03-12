"""
Authentication context middleware.

Populates:
  - request.state.supabase
  - request.state.user (when Authorization: Bearer <jwt> is valid)
"""

import logging
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)


class AuthContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Always expose app-level supabase client on request.state for router consistency.
        request.state.supabase = getattr(request.app.state, "supabase", None)
        request.state.user = None

        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            if token and request.state.supabase is not None:
                try:
                    user_resp = request.state.supabase.auth.get_user(token)
                    if getattr(user_resp, "user", None):
                        raw_user = user_resp.user
                        user_metadata = getattr(raw_user, "user_metadata", None) or {}
                        request.state.user = {
                            "id": raw_user.id,
                            "email": raw_user.email,
                            "user_metadata": user_metadata,
                            "gender": (user_metadata.get("gender") if isinstance(user_metadata, dict) else None),
                            "first_name": (user_metadata.get("first_name") if isinstance(user_metadata, dict) else None),
                            "last_name": (user_metadata.get("last_name") if isinstance(user_metadata, dict) else None),
                            "phone": (user_metadata.get("phone") if isinstance(user_metadata, dict) else None),
                        }
                except Exception:
                    # Keep request anonymous if token is invalid; protected routes should enforce auth.
                    logger.debug("Invalid auth token in AuthContextMiddleware")

        return await call_next(request)
