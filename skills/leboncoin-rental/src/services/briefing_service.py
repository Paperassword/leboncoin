from __future__ import annotations

import re
from typing import Mapping

from ..briefing import generate_message_briefing
from ..llm.extractor import ExtractionCallable
from ..storage.repositories import MessageRecord, MessageRepository
from .unread_messages import (
    CheckUnreadMessagesResult,
    UnreadMessageSource,
    check_unread_messages,
)

_STATUS_LABELS = {
    "created": "新建",
    "updated": "更新",
    "unchanged": "未变化",
    "failed": "失败",
}

_EXTRACTION_STATUS_LABELS = {
    "ok": "成功",
    "failed": "失败",
    "skipped": "跳过",
}


def build_unread_message_briefing(
    result: CheckUnreadMessagesResult,
    *,
    message_repository: MessageRepository | None = None,
) -> str:
    repository = message_repository or MessageRepository()

    lines = [
        "未读消息检查简报",
        (
            f"- 概览: 抓取 {result.fetched_count} 条，去重后 {result.deduplicated_count} 条"
            f"（重复 {result.duplicate_count} 条）"
        ),
        (
            f"- 处理结果: 新建 {result.created_count}，更新 {result.updated_count}，"
            f"未变化 {result.unchanged_count}，失败 {result.failed_count}"
        ),
    ]

    if not result.items:
        lines.append("- 暂无可简报消息。")
        return "\n".join(lines)

    for index, item in enumerate(result.items, start=1):
        status_label = _STATUS_LABELS.get(item.status, item.status)
        extraction_label = _EXTRACTION_STATUS_LABELS.get(
            item.extraction_status, item.extraction_status
        )

        lines.append("")
        lines.append(f"[{index}] {status_label}｜提取{extraction_label}")
        lines.append(
            f"- 消息ID: {item.external_message_id or item.source_message_id or '未知'}"
        )
        lines.append(f"- 线程ID: {item.thread_id or '未知'}")

        if item.error:
            lines.append(f"- 说明: {_sanitize_text(item.error)}")

        message_record = _resolve_message_record(repository, item.repository_message_id)
        if message_record is None:
            lines.append("- 简报: 暂无结构化消息内容")
            continue

        extracted_payload = _build_extracted_payload(message_record)
        briefing = generate_message_briefing(
            extracted_payload,
            raw_text=_sanitize_text(message_record.raw_text),
        )
        lines.extend(f"  {line}" for line in briefing.splitlines())

    return "\n".join(lines)


def check_unread_messages_with_briefing(
    *,
    source: UnreadMessageSource | None = None,
    message_repository: MessageRepository | None = None,
    limit: int | None = None,
    listing_context: str | None = None,
    extraction_callable: ExtractionCallable | None = None,
) -> str:
    repository = message_repository or MessageRepository()
    check_result = check_unread_messages(
        source=source,
        message_repository=repository,
        limit=limit,
        listing_context=listing_context,
        extraction_callable=extraction_callable,
    )
    return build_unread_message_briefing(
        check_result,
        message_repository=repository,
    )


def _build_extracted_payload(
    message_record: MessageRecord,
) -> Mapping[str, object | None]:
    metadata = (
        message_record.metadata if isinstance(message_record.metadata, Mapping) else {}
    )
    listing = metadata.get("property_listing")
    parsed_listing = metadata.get("parsed_property_listing")

    return {
        "property_listing": _coerce_optional_text(listing)
        or _coerce_optional_text(parsed_listing),
        "name": message_record.sender_name,
        "age": message_record.age,
        "gender": message_record.gender,
        "work_school": message_record.work_school,
        "guarantor": message_record.guarantor,
        "move_in_date": message_record.move_in_date,
        "rental_duration": message_record.rental_duration,
    }


def _resolve_message_record(
    repository: MessageRepository,
    repository_message_id: str | None,
) -> MessageRecord | None:
    if not repository_message_id:
        return None
    return repository.get_by_id(repository_message_id)


def _coerce_optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _sanitize_text(text: str) -> str:
    collapsed = " ".join(text.split())
    return re.sub(r"<[^>]*>", "", collapsed)
