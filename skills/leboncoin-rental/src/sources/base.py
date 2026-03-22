from __future__ import annotations

from abc import ABC, abstractmethod
from importlib import import_module
from typing import Any

_MISSING = object()

try:
    _pydantic = import_module("pydantic")
    BaseModel = _pydantic.BaseModel
    Field = _pydantic.Field
except ModuleNotFoundError:

    class BaseModel:
        pass

    def Field(
        *,
        default: Any = _MISSING,
        default_factory: Any = None,
        min_length: int | None = None,
    ) -> Any:
        if default is not _MISSING:
            return default
        if default_factory is not None:
            return default_factory()
        return None


class SourceMessage(BaseModel):
    message_id: str = Field(min_length=1)
    thread_id: str | None = None
    sender_name: str | None = None
    preview_text: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class ParsedMessage(BaseModel):
    message_id: str = Field(min_length=1)
    thread_id: str | None = None
    body_text: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReplyResult(BaseModel):
    success: bool
    external_reply_id: str | None = None
    details: str | None = None


class MessageSource(ABC):
    source_name: str

    @abstractmethod
    def connect(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def fetch_messages(
        self, only_unread: bool = True, limit: int | None = None
    ) -> list[SourceMessage]:
        raise NotImplementedError

    @abstractmethod
    def parse_message(self, message: SourceMessage) -> ParsedMessage:
        raise NotImplementedError

    @abstractmethod
    def send_reply(self, message_id: str, reply_text: str) -> ReplyResult:
        raise NotImplementedError


class LeboncoinSource(MessageSource):
    source_name = "leboncoin"

    def connect(self) -> None:
        raise NotImplementedError("Leboncoin connection flow is not implemented yet.")

    def fetch_messages(
        self, only_unread: bool = True, limit: int | None = None
    ) -> list[SourceMessage]:
        raise NotImplementedError("Leboncoin message fetching is not implemented yet.")

    def parse_message(self, message: SourceMessage) -> ParsedMessage:
        raise NotImplementedError("Leboncoin message parsing is not implemented yet.")

    def send_reply(self, message_id: str, reply_text: str) -> ReplyResult:
        raise NotImplementedError("Leboncoin reply sending is not implemented yet.")
