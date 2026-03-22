from __future__ import annotations

# pyright: reportMissingImports=false

import tempfile
import unittest
from pathlib import Path

from src.models import Message
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository


class MessageRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "messages.db"
        init_database(database_path=self.database_path)
        self.repository = MessageRepository(
            DatabaseManager(database_path=self.database_path)
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_create_read_update_delete_message(self) -> None:
        created = self.repository.create(
            Message(
                external_message_id="ext-001",
                thread_id="thread-alpha",
                sender_name="Alice Martin",
                raw_text="Bonjour, je suis interessee par votre logement.",
                normalized_text="bonjour je suis interessee par votre logement",
                language="fr",
                is_unread=True,
                metadata={"source": "preview", "score": 0.92},
            )
        )

        read_back = self.repository.get_by_id(created.id)
        self.assertIsNotNone(read_back)
        assert read_back is not None
        self.assertEqual(read_back.external_message_id, "ext-001")
        self.assertTrue(read_back.is_unread)
        self.assertEqual(read_back.metadata["source"], "preview")

        by_external = self.repository.get_by_external_id("ext-001")
        self.assertIsNotNone(by_external)
        assert by_external is not None
        self.assertEqual(by_external.id, created.id)

        updated = self.repository.update_fields(
            created.id,
            is_unread=False,
            guarantor="visale",
            metadata={"source": "detail", "checked": True},
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertFalse(updated.is_unread)
        self.assertEqual(updated.guarantor, "visale")
        self.assertEqual(updated.metadata.get("source"), "detail")
        self.assertIs(updated.metadata.get("checked"), True)

        thread_messages = self.repository.list_by_thread("thread-alpha")
        self.assertEqual(len(thread_messages), 1)
        self.assertEqual(thread_messages[0].id, created.id)

        deleted = self.repository.delete(created.id)
        self.assertTrue(deleted)
        self.assertIsNone(self.repository.get_by_id(created.id))

    def test_batch_insert_and_upsert_by_external_message_id(self) -> None:
        batch = [
            Message(
                external_message_id="ext-100",
                thread_id="thread-batch",
                sender_name="Camille",
                raw_text="Bonjour, je travaille en CDI.",
                is_unread=True,
                metadata={"rank": 1},
            ),
            Message(
                external_message_id="ext-200",
                thread_id="thread-batch",
                sender_name="Julien",
                raw_text="Bonsoir, j'ai un garant.",
                is_unread=True,
                metadata={"rank": 2},
            ),
        ]

        inserted = self.repository.insert_many(batch)
        self.assertEqual(len(inserted), 2)

        duplicate = Message(
            external_message_id="ext-100",
            thread_id="thread-batch",
            sender_name="Camille",
            raw_text="Version dupliquee ignoree par insert_many.",
            is_unread=False,
            metadata={"rank": 9},
        )

        with_conflict_ignored = self.repository.insert_many(
            [duplicate], ignore_external_conflicts=True
        )
        self.assertEqual(len(with_conflict_ignored), 1)
        self.assertEqual(with_conflict_ignored[0].external_message_id, "ext-100")
        self.assertEqual(with_conflict_ignored[0].metadata.get("rank"), 1)
        self.assertTrue(with_conflict_ignored[0].is_unread)

        upserted = self.repository.upsert_many([duplicate])
        self.assertEqual(len(upserted), 1)
        self.assertEqual(
            upserted[0].raw_text,
            "Version dupliquee ignoree par insert_many.",
        )
        self.assertFalse(upserted[0].is_unread)
        self.assertEqual(upserted[0].metadata.get("rank"), 9)

        with self.assertRaises(ValueError):
            self.repository.upsert_many([Message(raw_text="Missing external id")])


if __name__ == "__main__":
    unittest.main()
