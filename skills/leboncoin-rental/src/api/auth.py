from __future__ import annotations

# pyright: reportMissingImports=false

import os
from dataclasses import dataclass

from fastapi import Header, HTTPException


def _parse_bool(value: str | None, *, default: bool) -> bool:
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


@dataclass(frozen=True)
class ApiAuthSettings:
    enabled: bool
    token: str | None

    @classmethod
    def from_env(cls) -> "ApiAuthSettings":
        token = os.getenv("API_AUTH_TOKEN")
        normalized_token = token.strip() if token else None
        enabled = _parse_bool(
            os.getenv("API_AUTH_ENABLED"),
            default=bool(normalized_token),
        )
        return cls(enabled=enabled, token=normalized_token or None)


def build_api_auth_guard(settings: ApiAuthSettings):
    if settings.enabled and not settings.token:
        raise RuntimeError(
            "API auth is enabled but no token is configured. Set API_AUTH_TOKEN or disable API_AUTH_ENABLED."
        )

    def require_api_token(authorization: str | None = Header(default=None)) -> None:
        if not settings.enabled:
            return

        if authorization is None:
            raise HTTPException(status_code=401, detail="Missing bearer token")

        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Invalid authorization header")

        if token != settings.token:
            raise HTTPException(status_code=401, detail="Invalid API token")

    return require_api_token
