from __future__ import annotations

import tempfile
import unittest
import importlib
from pathlib import Path

from src.models import Message
from src.services.unread_messages import (
    CheckUnreadMessagesResult,
    UnreadMessageCheckItem,
)
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository

_MODULE = importlib.import_module("src.services.briefing_service")
build_unread_message_briefing = _MODULE.build_unread_message_briefing


class BriefingServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "messages.db"
        init_database(database_path=self.database_path)
        self.repository = MessageRepository(
            DatabaseManager(database_path=self.database_path)
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_build_unread_message_briefing_formats_populated_message(self) -> None:
        created = self.repository.create(
            Message(
                external_message_id="msg-1",
                thread_id="thread-1",
                sender_name="Alice Martin",
                age=27,
                gender="femme",
                work_school="etudes",
                guarantor="visale",
                move_in_date="2026-09-01",
                rental_duration="12 mois",
                raw_text="<p>Bonjour</p> je m'appelle Alice Martin.",
                normalized_text="bonjour je m'appelle alice martin",
                language="fr",
            )
        )

        result = CheckUnreadMessagesResult(
            fetched_count=1,
            deduplicated_count=1,
            duplicate_count=0,
            created_count=1,
            updated_count=0,
            unchanged_count=0,
            failed_count=0,
            items=[
                UnreadMessageCheckItem(
                    source_message_id="msg-1",
                    external_message_id="msg-1",
                    thread_id="thread-1",
                    repository_message_id=created.id,
                    status="created",
                    extraction_status="ok",
                )
            ],
        )

        briefing = build_unread_message_briefing(
            result, message_repository=self.repository
        )

        self.assertIn("未读消息检查简报", briefing)
        self.assertIn("抓取 1 条，去重后 1 条（重复 0 条）", briefing)
        self.assertIn("处理结果: 新建 1，更新 0，未变化 0，失败 0", briefing)
        self.assertIn("[1] 新建｜提取成功", briefing)
        self.assertIn("- 消息ID: msg-1", briefing)
        self.assertIn("- 线程ID: thread-1", briefing)
        self.assertIn("- 姓名: Alice Martin", briefing)
        self.assertIn("- 年龄: 27岁", briefing)
        self.assertIn("- 性别: 女 (femme)", briefing)
        self.assertIn("- 担保: Visale担保 (visale)", briefing)
        self.assertIn("- 原始消息: Bonjour je m'appelle Alice Martin.", briefing)
        self.assertNotIn("<p>", briefing)

    def test_build_unread_message_briefing_handles_sparse_message(self) -> None:
        created = self.repository.create(
            Message(
                external_message_id="msg-2",
                thread_id="thread-2",
                sender_name=None,
                raw_text="   ",
                normalized_text=None,
                language="fr",
            )
        )

        result = CheckUnreadMessagesResult(
            fetched_count=1,
            deduplicated_count=1,
            duplicate_count=0,
            created_count=1,
            updated_count=0,
            unchanged_count=0,
            failed_count=0,
            items=[
                UnreadMessageCheckItem(
                    source_message_id="msg-2",
                    external_message_id="msg-2",
                    thread_id="thread-2",
                    repository_message_id=created.id,
                    status="created",
                    extraction_status="failed",
                    error="missing keys",
                )
            ],
        )

        briefing = build_unread_message_briefing(
            result, message_repository=self.repository
        )

        self.assertIn("[1] 新建｜提取失败", briefing)
        self.assertIn("- 房源: 未提及", briefing)
        self.assertIn("- 姓名: 未提及", briefing)
        self.assertIn("- 年龄: 未提及", briefing)
        self.assertIn("- 性别: 未提及", briefing)
        self.assertIn("- 原始消息: （空）", briefing)
        self.assertIn("- 说明: missing keys", briefing)

    def test_build_unread_message_briefing_handles_empty_result(self) -> None:
        result = CheckUnreadMessagesResult(
            fetched_count=0,
            deduplicated_count=0,
            duplicate_count=0,
            created_count=0,
            updated_count=0,
            unchanged_count=0,
            failed_count=0,
            items=[],
        )

        briefing = build_unread_message_briefing(
            result, message_repository=self.repository
        )

        self.assertIn("未读消息检查简报", briefing)
        self.assertIn("- 暂无可简报消息。", briefing)


if __name__ == "__main__":
    unittest.main()
