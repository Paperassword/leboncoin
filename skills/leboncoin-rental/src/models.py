from __future__ import annotations

from datetime import date, datetime
from importlib import import_module
from typing import Any

_MISSING = object()

try:
    _pydantic = import_module("pydantic")
    BaseModel = _pydantic.BaseModel
    ConfigDict = _pydantic.ConfigDict
    Field = _pydantic.Field
    field_validator = _pydantic.field_validator
except ModuleNotFoundError:

    class BaseModel:
        def __init__(self, **data: Any) -> None:
            for key, value in data.items():
                setattr(self, key, value)

        def model_dump(self) -> dict[str, Any]:
            return dict(self.__dict__)

    def ConfigDict(**kwargs: Any) -> dict[str, Any]:
        return dict(kwargs)

    def Field(
        default: Any = _MISSING,
        *,
        default_factory: Any = None,
        min_length: int | None = None,
        ge: int | float | None = None,
        le: int | float | None = None,
        gt: int | float | None = None,
    ) -> Any:
        _ = (min_length, ge, le, gt)
        if default is not _MISSING:
            return default
        if default_factory is not None:
            return default_factory()
        return None

    def field_validator(*field_names: str) -> Any:
        _ = field_names

        def decorator(func: Any) -> Any:
            return func

        return decorator


def _validate_date_like(value: str, field_name: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} cannot be empty")

    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    try:
        date.fromisoformat(normalized)
        return value
    except ValueError:
        pass

    try:
        datetime.fromisoformat(normalized)
        return value
    except ValueError as exc:
        raise ValueError(
            f"{field_name} must be date-like (ISO date or datetime string)"
        ) from exc


class RenterInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    age: int = Field(ge=16, le=100)
    gender: str = Field(min_length=1)
    work_school: str = Field(min_length=1)
    guarantor: str = Field(min_length=1)
    move_in_date: str = Field(min_length=1)
    rental_duration: str = Field(min_length=1)

    @field_validator("move_in_date")
    @classmethod
    def validate_move_in_date(cls, value: str) -> str:
        return _validate_date_like(value, "move_in_date")


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str = Field(default="leboncoin", min_length=1)
    external_message_id: str | None = None
    thread_id: str | None = None
    sender_name: str | None = None
    age: int | None = Field(default=None, ge=16, le=100)
    gender: str | None = None
    work_school: str | None = None
    guarantor: str | None = None
    move_in_date: str | None = None
    rental_duration: str | None = None
    raw_text: str = Field(min_length=1)
    normalized_text: str | None = None
    language: str | None = None
    message_timestamp: str | None = None
    is_unread: bool = True
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("move_in_date")
    @classmethod
    def validate_message_move_in_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_date_like(value, "move_in_date")

    @field_validator("message_timestamp")
    @classmethod
    def validate_message_timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_date_like(value, "message_timestamp")


class PropertyListing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str = Field(default="leboncoin", min_length=1)
    external_listing_id: str | None = None
    title: str = Field(min_length=1)
    city: str | None = None
    postal_code: str | None = None
    address: str | None = None
    rent_amount: float | None = Field(default=None, ge=0)
    charges_amount: float | None = Field(default=None, ge=0)
    currency: str = Field(default="EUR", min_length=1)
    area_sqm: float | None = Field(default=None, gt=0)
    rooms: int | None = Field(default=None, gt=0)
    furnished: bool = False
    availability_date: str | None = None
    status: str = Field(default="active", min_length=1)
    listing_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("availability_date")
    @classmethod
    def validate_availability_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_date_like(value, "availability_date")


class ReplyTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    language: str = Field(default="fr", min_length=1)
    category: str | None = None
    tone: str | None = None
    content: str = Field(min_length=1)
    variables: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True
