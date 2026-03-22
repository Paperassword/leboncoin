from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

REDACTED = "***REDACTED***"

_SENSITIVE_KEYWORDS = {
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credentials",
    "password",
    "passwd",
    "secret",
    "set-cookie",
    "token",
}

_SENSITIVE_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|authorization|cookie|password|passwd|secret|token)\b\s*[:=]"
)


def redact_data(value: Any, *, max_string_length: int = 512) -> Any:
    if isinstance(value, Mapping):
        redacted: dict[str, Any] = {}
        for key, raw_item in value.items():
            key_str = str(key)
            if _is_sensitive_key(key_str):
                redacted[key_str] = REDACTED
                continue
            redacted[key_str] = redact_data(
                raw_item, max_string_length=max_string_length
            )
        return redacted

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [
            redact_data(item, max_string_length=max_string_length) for item in value
        ]

    if isinstance(value, bytes):
        return REDACTED

    if isinstance(value, str):
        normalized = value.strip()
        if _looks_like_secret_value(normalized):
            return REDACTED
        if len(value) > max_string_length:
            return f"{value[:max_string_length]}..."
        return value

    return value


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_")
    return any(keyword in normalized for keyword in _SENSITIVE_KEYWORDS)


def _looks_like_secret_value(value: str) -> bool:
    lowered = value.lower()
    if lowered.startswith("bearer "):
        return True
    if lowered.startswith("basic "):
        return True
    if lowered.startswith("token "):
        return True
    if _SENSITIVE_ASSIGNMENT_PATTERN.search(value):
        return True
    if ";" in value and "=" in value:
        cookie_pairs = [part for part in value.split(";") if "=" in part]
        if cookie_pairs:
            return True
    return False
