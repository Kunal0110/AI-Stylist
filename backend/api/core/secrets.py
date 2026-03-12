"""
Secret loading helper.

Resolution order:
1) Direct environment variable (fast path).
2) Google Secret Manager (optional) when SECRET_MANAGER_ENABLED=true.

This allows local development with .env while supporting production secret storage.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional


class SecretError(RuntimeError):
    pass


@lru_cache(maxsize=256)
def _gsm_access(secret_name: str, version: str = "latest") -> Optional[str]:
    if os.getenv("SECRET_MANAGER_ENABLED", "false").lower() != "true":
        return None

    project_id = os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("GCP_PROJECT_ID")
    if not project_id:
        return None

    try:
        from google.cloud import secretmanager  # type: ignore
    except Exception:
        return None

    client = secretmanager.SecretManagerServiceClient()
    resource = f"projects/{project_id}/secrets/{secret_name}/versions/{version}"
    response = client.access_secret_version(request={"name": resource})
    return response.payload.data.decode("utf-8")


def get_secret(env_key: str, *, required: bool = False, default: Optional[str] = None) -> Optional[str]:
    value = os.getenv(env_key)
    if value not in (None, ""):
        return value

    # Optional mapping override: FOO_ENV -> my-secret-name
    mapped_secret_name = os.getenv(f"{env_key}_SECRET_NAME") or env_key
    gsm_value = _gsm_access(mapped_secret_name)
    if gsm_value not in (None, ""):
        return gsm_value

    if required and default is None:
        raise SecretError(
            f"Missing required secret '{env_key}'. Set env var directly or configure Secret Manager"
        )
    return default
