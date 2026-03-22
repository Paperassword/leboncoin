from __future__ import annotations

# pyright: reportMissingImports=false

import tempfile
import unittest
from pathlib import Path

from src.models import Message
from src.storage.database import DatabaseManager, init_database
from src.storage.fts import KeywordSearchService
from src.storage.repositories import MessageRepository


class KeywordSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "keyword-search.db"
        init_database(database_path=self.database_path)

        self.database_manager = DatabaseManager(database_path=self.database_path)
        self.message_repository = MessageRepository(self.database_manager)
        self.service = KeywordSearchService(self.database_manager)

        self.first = self.message_repository.create(
            Message(
                external_message_id="fts-001",
                thread_id="thread-a",
                sender_name="Alice",
                work_school="CDI",
                guarantor="visale",
                raw_text="Bonjour, je travaille en CDI et j'ai un garant visale.",
                metadata={"intent": "visit", "priority": "high"},
            )
        )
        self.second = self.message_repository.create(
            Message(
                external_message_id="fts-002",
                thread_id="thread-a",
                sender_name="Bruno",
                work_school="CDD",
                raw_text="Bonsoir, je travaille en CDD et je peux visiter cette semaine.",
                metadata={"intent": "question", "priority": "low"},
            )
        )
        self.third = self.message_repository.create(
            Message(
                external_message_id="fts-003",
                thread_id="thread-b",
                sender_name="Chloe",
                work_school="etudiante",
                guarantor="parents",
                raw_text="Bonjour, je suis etudiante avec garant et dossier complet.",
                metadata={"intent": "visit", "priority": "medium"},
            )
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_keyword_search_matches_messages_and_returns_snippet(self) -> None:
        results = self.service.keyword_search("garant", limit=10)

        self.assertGreaterEqual(len(results), 2)
        external_ids = {item.message.external_message_id for item in results}
        self.assertIn("fts-001", external_ids)
        self.assertIn("fts-003", external_ids)
        self.assertTrue(
            any(item.snippet and "<b>garant</b>" in item.snippet for item in results)
        )

    def test_keyword_search_supports_boolean_query_and_filters(self) -> None:
        results = self.service.keyword_search(
            "cdi OR etudiante",
            filters={"thread_id": "thread-b", "metadata.intent": "visit"},
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].message.external_message_id, "fts-003")

    def test_keyword_search_handles_empty_query_safely(self) -> None:
        self.assertEqual(self.service.keyword_search(""), [])
        self.assertEqual(self.service.keyword_search("   "), [])


if __name__ == "__main__":
    unittest.main()
