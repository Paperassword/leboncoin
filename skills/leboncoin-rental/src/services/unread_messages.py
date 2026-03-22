from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import inspect
from typing import Any, Literal, Protocol
from typing import cast

from ..llm.extractor import ExtractionCallable, ExtractionError, extract_renter_info
from ..models import Message
from ..parsers import parse_message_html
from ..sources.base import SourceMessage
from ..storage.repositories import MessageRecord, MessageRepository

ItemStatus = Literal["created", "updated", "unchanged", "failed"]
ExtractionStatus = Literal["ok", "failed", "skipped"]


@dataclass(frozen=True)
class UnreadMessageCheckItem:
    source_message_id: str
    external_message_id: str | None
    thread_id: str | None
    repository_message_id: str | None
    status: ItemStatus
    extraction_status: ExtractionStatus
    error: str | None = None


@dataclass(frozen=True)
class CheckUnreadMessagesResult:
    fetched_count: int
    deduplicated_count: int
    duplicate_count: int
    created_count: int
    updated_count: int
    unchanged_count: int
    failed_count: int
    items: list[UnreadMessageCheckItem]


class UnreadMessageSource(Protocol):
    def fetch_unread_messages(
        self, limit: int | None = None
    ) -> list[SourceMessage]: ...

    def fetch_messages(
        self, only_unread: bool = True, limit: int | None = None
    ) -> list[SourceMessage]: ...

    def open_message(self, message_id: str) -> str: ...


@dataclass(frozen=True)
class _ParsedPreviewData:
    body_text: str | None
    sender_name: str | None
    timestamp: str | None
    metadata: dict[str, Any]


def check_unread_messages(
    *,
    source: UnreadMessageSource | None = None,
    message_repository: MessageRepository | None = None,
    limit: int | None = None,
    listing_context: str | None = None,
    extraction_callable: ExtractionCallable | None = None,
    only_unread: bool = True,
) -> CheckUnreadMessagesResult:
    if source is None:
        from ..sources.leboncoin import LeboncoinSource

        resolved_source: UnreadMessageSource = LeboncoinSource()
    else:
        resolved_source = source
    repository = message_repository or MessageRepository()

    fetched = resolved_source.fetch_unread_messages(limit=limit) if only_unread else resolved_source.fetch_messages(limit=limit)
    unique_previews, duplicate_count = _deduplicate_previews(fetched)

    items: list[UnreadMessageCheckItem] = []
    created_count = 0
    updated_count = 0
    unchanged_count = 0
    failed_count = 0

    for preview in unique_previews:
        item = _process_single_preview(
            preview,
            source=resolved_source,
            repository=repository,
            listing_context=listing_context,
            extraction_callable=extraction_callable,
        )
        items.append(item)

        if item.status == "created":
            created_count += 1
        elif item.status == "updated":
            updated_count += 1
        elif item.status == "unchanged":
            unchanged_count += 1
        else:
            failed_count += 1

    return CheckUnreadMessagesResult(
        fetched_count=len(fetched),
        deduplicated_count=len(unique_previews),
        duplicate_count=duplicate_count,
        created_count=created_count,
        updated_count=updated_count,
        unchanged_count=unchanged_count,
        failed_count=failed_count,
        items=items,
    )


def _process_single_preview(
    preview: SourceMessage,
    *,
    source: UnreadMessageSource,
    repository: MessageRepository,
    listing_context: str | None,
    extraction_callable: ExtractionCallable | None,
) -> UnreadMessageCheckItem:
    source_message_id = (preview.message_id or "").strip()
    external_message_id = _normalize_identifier(source_message_id)

    if not source_message_id:
        return UnreadMessageCheckItem(
            source_message_id="",
            external_message_id=None,
            thread_id=preview.thread_id,
            repository_message_id=None,
            status="failed",
            extraction_status="skipped",
            error="source message id is empty",
        )

    try:
        parsed_data = _parse_preview(
            source,
            preview,
            listing_context=listing_context,
            extraction_callable=extraction_callable,
        )
    except Exception as exc:
        return UnreadMessageCheckItem(
            source_message_id=source_message_id,
            external_message_id=external_message_id,
            thread_id=preview.thread_id,
            repository_message_id=None,
            status="failed",
            extraction_status="skipped",
            error=f"failed to parse message detail: {exc}",
        )

    raw_text = _first_non_empty(parsed_data.body_text, preview.preview_text)
    if not raw_text:
        return UnreadMessageCheckItem(
            source_message_id=source_message_id,
            external_message_id=external_message_id,
            thread_id=preview.thread_id,
            repository_message_id=None,
            status="failed",
            extraction_status="skipped",
            error="message body is empty after parsing detail and preview",
        )

    extraction_status: ExtractionStatus
    extraction_error: str | None
    extracted_age: int | None
    extracted_gender: str | None
    extracted_work_school: str | None
    extracted_guarantor: str | None
    extracted_move_in_date: str | None
    extracted_rental_duration: str | None
    extraction_confidence: float | None

    extracted_from_source = _read_extracted_payload(parsed_data.metadata)
    should_reuse_source_extraction = extracted_from_source is not None
    if should_reuse_source_extraction:
        assert extracted_from_source is not None
        extraction_status = _read_extraction_status(parsed_data.metadata)
        extraction_error = _read_extraction_error(parsed_data.metadata)
        extracted_age = _to_optional_int(extracted_from_source.get("age"))
        extracted_gender = _to_optional_str(extracted_from_source.get("gender"))
        extracted_work_school = _to_optional_str(
            extracted_from_source.get("work_school")
        )
        extracted_guarantor = _to_optional_str(extracted_from_source.get("guarantor"))
        extracted_move_in_date = _to_optional_str(
            extracted_from_source.get("move_in_date")
        )
        extracted_rental_duration = _to_optional_str(
            extracted_from_source.get("rental_duration")
        )
        extraction_confidence = 1.0 if extraction_status == "ok" else None
    else:
        extraction_status = "skipped"
        extraction_error = None
        extracted_age = None
        extracted_gender = None
        extracted_work_school = None
        extracted_guarantor = None
        extracted_move_in_date = None
        extracted_rental_duration = None
        extraction_confidence = None

        try:
            renter = extract_renter_info(
                raw_text,
                listing_context=listing_context,
                extraction_callable=extraction_callable,
            )
            extraction_status = "ok"
            extracted_age = renter.age
            extracted_gender = renter.gender
            extracted_work_school = renter.work_school
            extracted_guarantor = renter.guarantor
            extracted_move_in_date = renter.move_in_date
            extracted_rental_duration = renter.rental_duration
            extraction_confidence = 1.0
        except ExtractionError as exc:
            extraction_status = "failed"
            extraction_error = str(exc)

    message_timestamp = _coerce_date_like(
        _first_non_empty(parsed_data.timestamp, _extract_preview_timestamp(preview))
    )

    metadata: dict[str, Any] = {
        "source_message_id": source_message_id,
        "source_thread_id": preview.thread_id,
        "source_preview": {
            "sender_name": preview.sender_name,
            "preview_text": preview.preview_text,
            "raw_payload": preview.raw_payload,
        },
        "parsed": {
            "sender": parsed_data.sender_name,
            "timestamp": parsed_data.timestamp,
        },
        "extraction_status": extraction_status,
    }
    if parsed_data.metadata:
        metadata["source_parsed_metadata"] = parsed_data.metadata
    if extraction_error:
        metadata["extraction_error"] = extraction_error

    candidate = Message(
        platform="leboncoin",
        external_message_id=external_message_id,
        thread_id=_normalize_identifier(preview.thread_id),
        sender_name=_first_non_empty(parsed_data.sender_name, preview.sender_name),
        age=extracted_age,
        gender=extracted_gender,
        work_school=extracted_work_school,
        guarantor=extracted_guarantor,
        move_in_date=extracted_move_in_date,
        rental_duration=extracted_rental_duration,
        raw_text=raw_text,
        normalized_text=" ".join(raw_text.split()),
        language="fr",
        message_timestamp=message_timestamp,
        is_unread=True,
        extraction_confidence=extraction_confidence,
        metadata=metadata,
    )

    existing = (
        repository.get_by_external_id(external_message_id)
        if external_message_id is not None
        else None
    )
    if existing is None:
        created = repository.create(candidate)
        return UnreadMessageCheckItem(
            source_message_id=source_message_id,
            external_message_id=external_message_id,
            thread_id=preview.thread_id,
            repository_message_id=created.id,
            status="created",
            extraction_status=extraction_status,
            error=extraction_error,
        )

    changes = _build_message_updates(existing, candidate)
    if not changes:
        return UnreadMessageCheckItem(
            source_message_id=source_message_id,
            external_message_id=external_message_id,
            thread_id=preview.thread_id,
            repository_message_id=existing.id,
            status="unchanged",
            extraction_status=extraction_status,
            error=extraction_error,
        )

    updated = repository.update_fields(existing.id, **changes)
    if updated is None:
        return UnreadMessageCheckItem(
            source_message_id=source_message_id,
            external_message_id=external_message_id,
            thread_id=preview.thread_id,
            repository_message_id=existing.id,
            status="failed",
            extraction_status=extraction_status,
            error="message disappeared before update",
        )

    return UnreadMessageCheckItem(
        source_message_id=source_message_id,
        external_message_id=external_message_id,
        thread_id=preview.thread_id,
        repository_message_id=updated.id,
        status="updated",
        extraction_status=extraction_status,
        error=extraction_error,
    )


def _deduplicate_previews(
    previews: list[SourceMessage],
) -> tuple[list[SourceMessage], int]:
    deduplicated: list[SourceMessage] = []
    seen: set[str] = set()
    duplicate_count = 0

    for preview in previews:
        external_message_id = _normalize_identifier(preview.message_id)
        if external_message_id is not None:
            dedup_key = f"external:{external_message_id}"
        else:
            dedup_key = f"thread:{_normalize_identifier(preview.thread_id) or ''}|preview:{(preview.preview_text or '').strip()}"

        if dedup_key in seen:
            duplicate_count += 1
            continue
        seen.add(dedup_key)
        deduplicated.append(preview)

    return deduplicated, duplicate_count


def _build_message_updates(
    existing: MessageRecord,
    candidate: Message,
) -> dict[str, Any]:
    payload = candidate.model_dump()
    candidate_values = {
        "thread_id": payload.get("thread_id"),
        "sender_name": payload.get("sender_name"),
        "age": payload.get("age"),
        "gender": payload.get("gender"),
        "work_school": payload.get("work_school"),
        "guarantor": payload.get("guarantor"),
        "move_in_date": payload.get("move_in_date"),
        "rental_duration": payload.get("rental_duration"),
        "raw_text": payload.get("raw_text"),
        "normalized_text": payload.get("normalized_text"),
        "language": payload.get("language"),
        "message_timestamp": payload.get("message_timestamp"),
        "is_unread": payload.get("is_unread"),
        "extraction_confidence": payload.get("extraction_confidence"),
        "metadata": payload.get("metadata"),
    }

    changes: dict[str, Any] = {}
    for field_name, new_value in candidate_values.items():
        if getattr(existing, field_name) != new_value:
            changes[field_name] = new_value
    return changes


def _extract_preview_timestamp(preview: SourceMessage) -> str | None:
    payload = preview.raw_payload or {}
    if not isinstance(payload, dict):
        return None
    value = payload.get("timestamp")
    if value is None:
        return None
    return str(value).strip() or None


def _parse_preview(
    source: UnreadMessageSource,
    preview: SourceMessage,
    *,
    listing_context: str | None,
    extraction_callable: ExtractionCallable | None,
) -> _ParsedPreviewData:
    parse_message_callable = getattr(source, "parse_message", None)
    if callable(parse_message_callable):
        parsed = _call_source_parse_message(
            parse_message_callable,
            preview,
            listing_context=listing_context,
            extraction_callable=extraction_callable,
        )
        metadata = getattr(parsed, "metadata", None)
        normalized_metadata = metadata if isinstance(metadata, dict) else {}
        return _ParsedPreviewData(
            body_text=_first_non_empty(getattr(parsed, "body_text", None)),
            sender_name=_first_non_empty(
                _to_optional_str(normalized_metadata.get("sender")),
                preview.sender_name,
            ),
            timestamp=_first_non_empty(
                _to_optional_str(normalized_metadata.get("timestamp")),
                _extract_preview_timestamp(preview),
            ),
            metadata=normalized_metadata,
        )

    detail_html = source.open_message(preview.message_id)
    parsed_html = parse_message_html(detail_html)
    return _ParsedPreviewData(
        body_text=_first_non_empty(parsed_html.body_text),
        sender_name=_first_non_empty(parsed_html.sender, preview.sender_name),
        timestamp=_first_non_empty(
            parsed_html.timestamp,
            _extract_preview_timestamp(preview),
        ),
        metadata={},
    )


def _call_source_parse_message(
    parse_message_callable: Any,
    preview: SourceMessage,
    *,
    listing_context: str | None,
    extraction_callable: ExtractionCallable | None,
) -> Any:
    try:
        signature = inspect.signature(parse_message_callable)
    except (TypeError, ValueError):
        signature = None

    accepts_kwargs = False
    accepts_listing_context = False
    if signature is not None:
        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in signature.parameters.values()
        )
        accepts_listing_context = "listing_context" in signature.parameters

    if accepts_kwargs or accepts_listing_context:
        return parse_message_callable(
            preview,
            listing_context=listing_context,
            extraction_callable=extraction_callable,
        )
    return parse_message_callable(preview)


def _read_extracted_payload(metadata: dict[str, Any]) -> dict[str, Any] | None:
    payload = metadata.get("extracted")
    if isinstance(payload, dict):
        return payload
    return None


def _read_extraction_status(metadata: dict[str, Any]) -> ExtractionStatus:
    value = _to_optional_str(metadata.get("extraction_status"))
    if value in {"ok", "failed", "skipped"}:
        return cast(ExtractionStatus, value)
    return cast(ExtractionStatus, "skipped")


def _read_extraction_error(metadata: dict[str, Any]) -> str | None:
    return _to_optional_str(metadata.get("extraction_error"))


def _coerce_date_like(value: str | None) -> str | None:
    normalized = (value or "").strip()
    if not normalized:
        return None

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
    except ValueError:
        return None


def _first_non_empty(*values: str | None) -> str | None:
    for value in values:
        normalized = (value or "").strip()
        if normalized:
            return normalized
    return None


def _normalize_identifier(value: str | None) -> str | None:
    normalized = (value or "").strip()
    return normalized or None


def _to_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def _to_optional_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None
