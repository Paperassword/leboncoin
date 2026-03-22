from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .redaction import redact_data


@dataclass(frozen=True)
class AppError(Exception):
    message: str
    code: str = "internal_error"
    status_code: int = 500
    details: Any | None = None

    def __str__(self) -> str:
        return self.message


def as_app_error(
    exc: BaseException,
    *,
    default_code: str = "internal_error",
    default_status_code: int = 500,
) -> AppError:
    if isinstance(exc, AppError):
        return exc

    return AppError(
        message=str(exc) or exc.__class__.__name__,
        code=default_code,
        status_code=default_status_code,
    )


def build_api_error_payload(
    *,
    message: str,
    code: str,
    details: Any | None = None,
    redact_details: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "message": message,
        "code": code,
        "details": None,
    }
    if details is not None:
        payload["details"] = redact_data(details) if redact_details else details
    return payload


def serialize_exception(
    exc: BaseException,
    *,
    redact_details: bool = True,
) -> dict[str, Any]:
    details = getattr(exc, "details", None)
    if redact_details and details is not None:
        details = redact_data(details)

    payload: dict[str, Any] = {
        "type": exc.__class__.__name__,
        "message": redact_data(str(exc)),
    }

    if isinstance(exc, AppError):
        payload["code"] = exc.code
        payload["status_code"] = exc.status_code
    if details is not None:
        payload["details"] = details

    cause = exc.__cause__ or exc.__context__
    if cause is not None:
        payload["cause"] = {
            "type": cause.__class__.__name__,
            "message": redact_data(str(cause)),
        }

    return payload
