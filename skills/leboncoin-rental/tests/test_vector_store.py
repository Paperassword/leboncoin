from __future__ import annotations

# pyright: reportMissingImports=false

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.models import Message
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository
from src.storage.vector_store import VectorStore


class VectorStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "vectors.db"
        init_database(database_path=self.database_path)
        database_manager = DatabaseManager(database_path=self.database_path)
        self.message_repository = MessageRepository(database_manager)
        self.vector_store = VectorStore(database_manager)

        message = self.message_repository.create(
            Message(
                external_message_id="vec-ext-001",
                thread_id="thread-vec",
                sender_name="Claire",
                raw_text="Bonjour, je suis interessee par cet appartement.",
            )
        )
        self.message_id = message.id

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_store_embedding_and_readback(self) -> None:
        vector = [0.25, -0.5, 1.0, 0.75]

        stored = self.vector_store.store_embedding(
            self.message_id,
            vector,
            model_name="test-model-v1",
        )
        read_back = self.vector_store.get_embedding(self.message_id)

        self.assertEqual(stored.message_id, self.message_id)
        self.assertEqual(stored.model_name, "test-model-v1")
        self.assertEqual(stored.dimensions, 4)
        self.assertIsNotNone(read_back)
        assert read_back is not None
        self.assertEqual(read_back.model_name, "test-model-v1")
        self.assertEqual(read_back.dimensions, 4)
        self.assertEqual(len(read_back.embedding_blob), 16)
        for expected, actual in zip(vector, read_back.vector):
            self.assertAlmostEqual(expected, actual, places=6)
        self.assertTrue(read_back.created_at)

        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT embedding FROM messages WHERE id = :message_id",
                {"message_id": self.message_id},
            ).fetchone()
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row[0], read_back.embedding_blob)

    def test_store_embedding_upserts_existing_row(self) -> None:
        self.vector_store.store_embedding(
            self.message_id,
            [1.0, 0.0],
            model_name="model-v1",
        )
        updated = self.vector_store.store_embedding(
            self.message_id,
            [0.1, 0.2, 0.3],
            model_name="model-v2",
        )

        self.assertEqual(updated.model_name, "model-v2")
        self.assertEqual(updated.dimensions, 3)
        for expected, actual in zip([0.1, 0.2, 0.3], updated.vector):
            self.assertAlmostEqual(expected, actual, places=6)

    def test_get_capabilities_reports_unavailable_sqlite_vec(self) -> None:
        with patch(
            "src.storage.vector_store._import_sqlite_vec_module",
            side_effect=ImportError("sqlite_vec not installed"),
        ):
            capabilities = self.vector_store.get_capabilities()

        self.assertFalse(capabilities.sqlite_vec_available)
        self.assertIsNotNone(capabilities.sqlite_vec_error)
        assert capabilities.sqlite_vec_error is not None
        self.assertIn("import failed", capabilities.sqlite_vec_error)


if __name__ == "__main__":
    unittest.main()
