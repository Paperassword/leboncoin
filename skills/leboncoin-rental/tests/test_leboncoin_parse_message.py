from __future__ import annotations

import unittest
from typing import cast

from src.sources.base import SourceMessage
from src.sources.leboncoin import LeboncoinSource


def _source_message(
    *,
    message_id: str,
    thread_id: str | None,
    sender_name: str | None,
    preview_text: str | None,
    raw_payload: dict[str, object] | None = None,
) -> SourceMessage:
    payload = {
        "message_id": message_id,
        "thread_id": thread_id,
        "sender_name": sender_name,
        "preview_text": preview_text,
        "raw_payload": raw_payload or {},
    }
    model_validate = getattr(SourceMessage, "model_validate", None)
    if callable(model_validate):
        return cast(SourceMessage, model_validate(payload))

    fallback = SourceMessage()
    for key, value in payload.items():
        setattr(fallback, key, value)
    return fallback


class _SourceForParseMessageTests(LeboncoinSource):
    def __init__(self, html_by_message_id: dict[str, str]) -> None:
        super().__init__()
        self._html_by_message_id = html_by_message_id

    def open_message(self, message_id: str) -> str:
        return self._html_by_message_id[message_id]


class ParseMessageTests(unittest.TestCase):
    def test_parse_message_uses_parser_and_extractor_pipeline(self) -> None:
        source = _SourceForParseMessageTests(
            {
                "msg-1": "<main><article data-qa-id='message-content'><div data-qa-id='sender'>Alice Martin</div><time datetime='2026-03-16T09:00:00Z'>Aujourd'hui</time><p>Bonjour, je m'appelle Alice Martin. J'ai 27 ans, je suis etudiante avec garant visale. Disponible 2026-09-01 pour 12 mois.</p></article></main>"
            }
        )
        message = _source_message(
            message_id="msg-1",
            thread_id="thread-1",
            sender_name="Alice",
            preview_text="preview",
            raw_payload={"timestamp": "2026-03-16T09:00:00Z"},
        )

        parsed = source.parse_message(message)

        self.assertEqual(parsed.message_id, "msg-1")
        self.assertEqual(parsed.thread_id, "thread-1")
        self.assertIn("Alice Martin", parsed.body_text)
        self.assertEqual(parsed.metadata.get("extraction_status"), "ok")
        extracted = parsed.metadata.get("extracted", {})
        self.assertEqual(extracted.get("age"), 27)
        self.assertEqual(extracted.get("guarantor"), "visale")

    def test_parse_message_keeps_body_when_extraction_fails(self) -> None:
        source = _SourceForParseMessageTests(
            {
                "msg-2": "<main><article data-qa-id='message-content'><p>Message incomplet sans details exploitables.</p></article></main>"
            }
        )
        message = _source_message(
            message_id="msg-2",
            thread_id="thread-2",
            sender_name=None,
            preview_text=None,
        )

        parsed = source.parse_message(message)

        self.assertIn("Message incomplet", parsed.body_text)
        self.assertEqual(parsed.metadata.get("extraction_status"), "failed")
        self.assertIn("extraction_error", parsed.metadata)

    def test_parse_message_accepts_listing_context_and_extraction_override(
        self,
    ) -> None:
        source = _SourceForParseMessageTests(
            {
                "msg-3": "<main><article data-qa-id='message-content'><p>Bonjour, je cherche un logement.</p></article></main>"
            }
        )
        message = _source_message(
            message_id="msg-3",
            thread_id="thread-3",
            sender_name="Alice",
            preview_text="Bonjour",
            raw_payload={"timestamp": "2026-03-16T10:00:00Z"},
        )

        parsed = source.parse_message(
            message,
            listing_context="Studio Lille",
            extraction_callable=lambda prompt, response_model: {
                "property_listing": "Studio Lille",
                "name": "Alice Martin",
                "age": "31",
                "gender": "femme",
                "work_school": "salariee",
                "guarantor": "visale",
                "move_in_date": "2026-10-01",
                "rental_duration": "12 mois",
            },
        )

        self.assertEqual(parsed.metadata.get("extraction_status"), "ok")
        extracted = parsed.metadata.get("extracted", {})
        self.assertEqual(extracted.get("age"), 31)


if __name__ == "__main__":
    unittest.main()
