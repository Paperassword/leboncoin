from __future__ import annotations

import logging
from typing import Any

from .errors import serialize_exception
from .redaction import redact_data


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s %(levelname)s [%(name)s] %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


def log_event(
    logger: logging.Logger,
    *,
    message: str,
    level: int = logging.INFO,
    context: dict[str, Any] | None = None,
) -> None:
    safe_context = redact_data(context or {})
    logger.log(level, "%s | context=%s", message, safe_context)


def log_exception(
    logger: logging.Logger,
    *,
    message: str,
    exc: BaseException,
    context: dict[str, Any] | None = None,
) -> None:
    safe_context = redact_data(context or {})
    safe_exception = serialize_exception(exc)
    logger.error(
        "%s | error=%s | context=%s",
        message,
        safe_exception,
        safe_context,
        exc_info=exc,
    )
