from __future__ import annotations

# pyright: reportMissingImports=false

import tempfile
import unittest
from pathlib import Path

from src.models import Message
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository
from src.storage.search import SemanticSearchService
from src.storage.vector_store import VectorStore


class SemanticSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "semantic-search.db"
        init_database(database_path=self.database_path)

        self.database_manager = DatabaseManager(database_path=self.database_path)
        self.message_repository = MessageRepository(self.database_manager)
        self.vector_store = VectorStore(self.database_manager)
        self.model_name = "test-model-v1"

        first = self.message_repository.create(
            Message(
                external_message_id="sem-001",
                thread_id="thread-a",
                sender_name="Alice",
                raw_text="Bonjour, je travaille en CDI et je cherche un studio.",
                metadata={"intent": "visit", "priority": "high"},
            )
        )
        second = self.message_repository.create(
            Message(
                external_message_id="sem-002",
                thread_id="thread-a",
                sender_name="Bruno",
                raw_text="Salut, je suis etudiant et j'ai un garant.",
                metadata={"intent": "visit", "priority": "medium"},
            )
        )
        third = self.message_repository.create(
            Message(
                external_message_id="sem-003",
                thread_id="thread-b",
                sender_name="Chloe",
                raw_text="Bonjour, annonce toujours disponible ?",
                metadata={"intent": "question", "priority": "low"},
            )
        )

        self.vector_store.store_embedding(
            first.id,
            [0.9, 0.1, 0.0],
            model_name=self.model_name,
        )
        self.vector_store.store_embedding(
            second.id,
            [0.5, 0.5, 0.0],
            model_name=self.model_name,
        )
        self.vector_store.store_embedding(
            third.id,
            [-1.0, 0.0, 0.0],
            model_name=self.model_name,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_semantic_search_ranks_by_similarity(self) -> None:
        service = SemanticSearchService(
            self.database_manager,
            embedding_function=lambda *_args, **_kwargs: [1.0, 0.0, 0.0],
        )

        results = service.semantic_search(
            "cdi garant",
            limit=3,
            model_name=self.model_name,
        )

        self.assertEqual(len(results), 3)
        self.assertEqual(
            [item.message.external_message_id for item in results],
            ["sem-001", "sem-002", "sem-003"],
        )
        self.assertGreater(results[0].similarity, results[1].similarity)
        self.assertGreater(results[1].similarity, results[2].similarity)

    def test_semantic_search_applies_sql_and_metadata_filters(self) -> None:
        service = SemanticSearchService(
            self.database_manager,
            embedding_function=lambda *_args, **_kwargs: [1.0, 0.0, 0.0],
        )

        results = service.semantic_search(
            "visite logement",
            model_name=self.model_name,
            filters={
                "thread_id": "thread-a",
                "metadata.intent": "visit",
                "metadata.priority": "high",
            },
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].message.external_message_id, "sem-001")

        with self.assertRaises(ValueError):
            service.semantic_search(
                "visite logement",
                model_name=self.model_name,
                filters={"unsupported": "value"},
            )


if __name__ == "__main__":
    unittest.main()
