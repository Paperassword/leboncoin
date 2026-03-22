from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import cast

from src.models import Message
from src.services import check_unread_messages
from src.sources.base import ParsedMessage, SourceMessage
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository


class _StubSource:
    def __init__(
        self,
        *,
        previews: list[SourceMessage],
        detail_html_by_message_id: dict[str, str],
    ) -> None:
        self._previews = previews
        self._detail_html_by_message_id = detail_html_by_message_id
        self.open_calls: list[str] = []

    def fetch_unread_messages(self, limit: int | None = None) -> list[SourceMessage]:
        if limit is None:
            return list(self._previews)
        return list(self._previews[:limit])

    def open_message(self, message_id: str) -> str:
        self.open_calls.append(message_id)
        return self._detail_html_by_message_id[message_id]


class _StubParseSource:
    def __init__(
        self,
        *,
        previews: list[SourceMessage],
        parsed_by_message_id: dict[str, dict[str, object]],
    ) -> None:
        self._previews = previews
        self._parsed_by_message_id = parsed_by_message_id
        self.parse_calls: list[str] = []

    def fetch_unread_messages(self, limit: int | None = None) -> list[SourceMessage]:
        if limit is None:
            return list(self._previews)
        return list(self._previews[:limit])

    def open_message(self, message_id: str) -> str:
        raise AssertionError(
            f"open_message should not be called (message_id={message_id})"
        )

    def parse_message(
        self,
        message: SourceMessage,
        *,
        listing_context: str | None = None,
        extraction_callable: object | None = None,
    ) -> ParsedMessage:
        message_id = message.message_id
        self.parse_calls.append(message_id)
        payload = self._parsed_by_message_id[message_id]
        model_validate = getattr(ParsedMessage, "model_validate", None)
        if callable(model_validate):
            return cast(ParsedMessage, model_validate(payload))

        fallback = ParsedMessage()
        for key, value in payload.items():
            setattr(fallback, key, value)
        return fallback


def _source_message(
    *,
    message_id: str,
    thread_id: str,
    sender_name: str,
    preview_text: str,
    raw_payload: dict[str, object],
) -> SourceMessage:
    payload = {
        "message_id": message_id,
        "thread_id": thread_id,
        "sender_name": sender_name,
        "preview_text": preview_text,
        "raw_payload": raw_payload,
    }

    model_validate = getattr(SourceMessage, "model_validate", None)
    if callable(model_validate):
        return cast(SourceMessage, model_validate(payload))

    fallback = SourceMessage()
    for key, value in payload.items():
        setattr(fallback, key, value)
    return fallback


def _valid_extraction_payload() -> dict[str, str]:
    return {
        "property_listing": "Studio Lille",
        "name": "Alice Martin",
        "age": "27",
        "gender": "femme",
        "work_school": "etudiante",
        "guarantor": "visale",
        "move_in_date": "2026-09-01",
        "rental_duration": "12 mois",
    }


class CheckUnreadMessagesServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "messages.db"
        init_database(database_path=self.database_path)
        self.repository = MessageRepository(
            DatabaseManager(database_path=self.database_path)
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_check_unread_messages_deduplicates_and_creates_records(self) -> None:
        previews = [
            _source_message(
                message_id="msg-1",
                thread_id="thread-1",
                sender_name="Alice",
                preview_text="Bonjour",
                raw_payload={"timestamp": "2026-03-16T09:00:00Z", "is_unread": True},
            ),
            _source_message(
                message_id="msg-1",
                thread_id="thread-1",
                sender_name="Alice duplicate",
                preview_text="Bonjour duplicate",
                raw_payload={"timestamp": "2026-03-16T09:01:00Z", "is_unread": True},
            ),
            _source_message(
                message_id="msg-2",
                thread_id="thread-2",
                sender_name="Bob",
                preview_text="Bonsoir",
                raw_payload={"timestamp": "2026-03-16T10:00:00Z", "is_unread": True},
            ),
        ]
        source = _StubSource(
            previews=previews,
            detail_html_by_message_id={
                "msg-1": "<main><article data-qa-id='message-content'><div data-qa-id='sender'>Alice</div><time datetime='2026-03-16T09:00:00Z'>Aujourd'hui</time><p>Bonjour, je m'appelle Alice Martin. J'ai 27 ans, je suis etudiante avec garant Visale. Disponible 2026-09-01 pour 12 mois.</p></article></main>",
                "msg-2": "<main><article data-qa-id='message-content'><div data-qa-id='sender'>Bob</div><time datetime='2026-03-16T10:00:00Z'>Aujourd'hui</time><p>Bonjour, je m'appelle Alice Martin. J'ai 27 ans, je suis etudiante avec garant Visale. Disponible 2026-09-01 pour 12 mois.</p></article></main>",
            },
        )

        result = check_unread_messages(
            source=source,
            message_repository=self.repository,
            extraction_callable=lambda prompt, response_model: (
                _valid_extraction_payload()
            ),
        )

        self.assertEqual(result.fetched_count, 3)
        self.assertEqual(result.deduplicated_count, 2)
        self.assertEqual(result.duplicate_count, 1)
        self.assertEqual(result.created_count, 2)
        self.assertEqual(result.updated_count, 0)
        self.assertEqual(result.unchanged_count, 0)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual([item.status for item in result.items], ["created", "created"])
        self.assertEqual(source.open_calls, ["msg-1", "msg-2"])

        self.assertEqual(self.repository.count_messages(), 2)
        self.assertIsNotNone(self.repository.get_by_external_id("msg-1"))
        self.assertIsNotNone(self.repository.get_by_external_id("msg-2"))

    def test_check_unread_messages_updates_existing_external_message(self) -> None:
        self.repository.create(
            message_id="local-1",
            message=Message(
                external_message_id="msg-1",
                thread_id="thread-1",
                sender_name="Old",
                raw_text="Old text",
                normalized_text="old text",
                language="fr",
                is_unread=False,
                metadata={"version": "old"},
            ),
        )

        source = _StubSource(
            previews=[
                _source_message(
                    message_id="msg-1",
                    thread_id="thread-1",
                    sender_name="Alice",
                    preview_text="Bonjour update",
                    raw_payload={
                        "timestamp": "2026-03-16T11:00:00Z",
                        "is_unread": True,
                    },
                )
            ],
            detail_html_by_message_id={
                "msg-1": "<main><article data-qa-id='message-content'><div data-qa-id='sender'>Alice</div><time datetime='2026-03-16T11:00:00Z'>Aujourd'hui</time><p>Bonjour, je m'appelle Alice Martin. J'ai 27 ans, je suis etudiante avec garant Visale. Disponible 2026-09-01 pour 12 mois.</p></article></main>"
            },
        )

        result = check_unread_messages(
            source=source,
            message_repository=self.repository,
            extraction_callable=lambda prompt, response_model: (
                _valid_extraction_payload()
            ),
        )

        self.assertEqual(result.created_count, 0)
        self.assertEqual(result.updated_count, 1)
        self.assertEqual(result.unchanged_count, 0)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual(result.items[0].status, "updated")

        updated = self.repository.get_by_external_id("msg-1")
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertTrue(updated.is_unread)
        self.assertEqual(updated.sender_name, "Alice")
        self.assertEqual(updated.raw_text[:7], "Bonjour")

    def test_check_unread_messages_keeps_record_when_extraction_fails(self) -> None:
        source = _StubSource(
            previews=[
                _source_message(
                    message_id="msg-x",
                    thread_id="thread-x",
                    sender_name="Noisy",
                    preview_text="Fallback preview text",
                    raw_payload={
                        "timestamp": "2026-03-16T12:00:00Z",
                        "is_unread": True,
                    },
                )
            ],
            detail_html_by_message_id={
                "msg-x": "<main><article data-qa-id='message-content'><p>Fallback preview text</p></article></main>"
            },
        )

        result = check_unread_messages(
            source=source,
            message_repository=self.repository,
            extraction_callable=lambda prompt, response_model: {"name": "bad payload"},
        )

        self.assertEqual(result.created_count, 1)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual(result.items[0].status, "created")
        self.assertEqual(result.items[0].extraction_status, "failed")
        self.assertIn("missing keys", result.items[0].error or "")

        created = self.repository.get_by_external_id("msg-x")
        self.assertIsNotNone(created)
        assert created is not None
        self.assertEqual(created.age, None)
        self.assertEqual(created.metadata.get("extraction_status"), "failed")

    def test_check_unread_messages_reuses_source_parse_pipeline(self) -> None:
        previews = [
            _source_message(
                message_id="msg-parse",
                thread_id="thread-parse",
                sender_name="Alice",
                preview_text="Bonjour preview",
                raw_payload={"timestamp": "2026-03-16T09:00:00Z", "is_unread": True},
            )
        ]
        source = _StubParseSource(
            previews=previews,
            parsed_by_message_id={
                "msg-parse": {
                    "message_id": "msg-parse",
                    "thread_id": "thread-parse",
                    "body_text": "Bonjour, je m'appelle Alice Martin.",
                    "metadata": {
                        "sender": "Alice Martin",
                        "timestamp": "2026-03-16T09:00:00Z",
                        "extraction_status": "ok",
                        "extracted": {
                            "age": 27,
                            "gender": "femme",
                            "work_school": "etudiante",
                            "guarantor": "visale",
                            "move_in_date": "2026-09-01",
                            "rental_duration": "12 mois",
                        },
                    },
                }
            },
        )

        result = check_unread_messages(
            source=source,
            message_repository=self.repository,
        )

        self.assertEqual(result.created_count, 1)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual(source.parse_calls, ["msg-parse"])

        created = self.repository.get_by_external_id("msg-parse")
        self.assertIsNotNone(created)
        assert created is not None
        self.assertEqual(created.age, 27)
        self.assertEqual(
            created.metadata.get("source_parsed_metadata", {}).get("extraction_status"),
            "ok",
        )


if __name__ == "__main__":
    unittest.main()
