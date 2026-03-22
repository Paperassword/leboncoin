from __future__ import annotations

import unittest
from dataclasses import dataclass

from src.openclaw.handler import (
    COMMAND_NAME,
    OpenClawCommandHandler,
    parse_command_options,
)


class OpenClawCommandTests(unittest.TestCase):
    def test_parse_defaults_from_command_entry(self) -> None:
        options = parse_command_options(f"{COMMAND_NAME}")

        self.assertEqual(options.action, "briefing")
        self.assertEqual(options.limit, 5)
        self.assertEqual(options.output, "text")
        self.assertIsNone(options.message_id)
        self.assertIsNone(options.query)
        self.assertFalse(options.dry_run)

    def test_parse_subcommand_and_options(self) -> None:
        options = parse_command_options(
            f"{COMMAND_NAME} check --limit 8 --query 'garant visale' --output markdown --dry-run"
        )

        self.assertEqual(options.action, "check")
        self.assertEqual(options.limit, 8)
        self.assertEqual(options.query, "garant visale")
        self.assertEqual(options.output, "markdown")
        self.assertTrue(options.dry_run)

    def test_help_response_is_friendly(self) -> None:
        text = OpenClawCommandHandler().handle(f"{COMMAND_NAME} --help")

        self.assertIn("Leboncoin Rental 命令说明", text)
        self.assertIn(f"用法: {COMMAND_NAME}", text)

    def test_briefing_entry_calls_real_service_contract(self) -> None:
        seen: dict[str, object] = {}

        def briefing_callable(
            *, limit: int | None = None, listing_context: str | None = None
        ) -> str:
            seen["limit"] = limit
            seen["listing_context"] = listing_context
            return "BRIEFING_OK"

        handler = OpenClawCommandHandler(briefing_callable=briefing_callable)
        text = handler.handle(
            f"{COMMAND_NAME} briefing --limit 3 --query 'studio lille'"
        )

        self.assertEqual(seen["limit"], 3)
        self.assertEqual(seen["listing_context"], "studio lille")
        self.assertIn("未读消息简报已生成", text)
        self.assertIn("BRIEFING_OK", text)

    def test_check_entry_includes_local_query_summary(self) -> None:
        @dataclass(frozen=True)
        class _Message:
            id: str
            sender_name: str | None

        @dataclass(frozen=True)
        class _SearchItem:
            message: _Message

        def keyword_search_callable(query: str, limit: int = 10):
            self.assertEqual(query, "visale")
            self.assertEqual(limit, 2)
            return [_SearchItem(_Message(id="m-1", sender_name="Alice"))]

        handler = OpenClawCommandHandler(
            briefing_callable=lambda **_: "CHECK_BRIEFING",
            keyword_search_callable=keyword_search_callable,
        )
        text = handler.handle(f"{COMMAND_NAME} check --limit 2 --query visale")

        self.assertIn("未读消息检查已完成", text)
        self.assertIn("CHECK_BRIEFING", text)
        self.assertIn("本地检索结果（query=visale）", text)
        self.assertIn("message_id=m-1", text)

    def test_markdown_output_is_applied(self) -> None:
        handler = OpenClawCommandHandler(briefing_callable=lambda **_: "CHECK_BRIEFING")
        text = handler.handle(f"{COMMAND_NAME} check --output markdown")

        self.assertIn("## 未读消息检查已完成", text)
        self.assertIn("### 参数预览", text)

    def test_reply_dry_run_skips_confirmation_step(self) -> None:
        @dataclass(frozen=True)
        class _Draft:
            message_id: str
            thread_id: str | None
            template_key: str
            template_source: str
            reply_text: str
            candidate_replies: tuple[str, ...]

        called = {"start": 0, "ready": 0}
        draft = _Draft(
            message_id="msg-1",
            thread_id="thread-1",
            template_key="standard_reply_v1",
            template_source="database",
            reply_text="Bonjour, merci pour votre message.",
            candidate_replies=("Bonjour, merci pour votre message.",),
        )

        def _start(_: object) -> object:
            called["start"] += 1
            return object()

        def _ready(_: object) -> bool:
            called["ready"] += 1
            return True

        handler = OpenClawCommandHandler(
            generate_reply_callable=lambda _: draft,
            start_reply_confirmation_callable=_start,
            is_reply_ready_callable=_ready,
        )
        text = handler.handle(f"{COMMAND_NAME} reply --message-id msg-1 --dry-run")

        self.assertEqual(called["start"], 0)
        self.assertEqual(called["ready"], 0)
        self.assertIn("confirmation_state: dry_run_skipped", text)

    def test_reply_entry_uses_draft_and_confirmation_flow(self) -> None:
        @dataclass(frozen=True)
        class _Draft:
            message_id: str
            thread_id: str | None
            template_key: str
            template_source: str
            reply_text: str
            candidate_replies: tuple[str, ...]

        @dataclass(frozen=True)
        class _Confirmation:
            state: str

        draft = _Draft(
            message_id="msg-1",
            thread_id="thread-1",
            template_key="standard_reply_v1",
            template_source="database",
            reply_text="Bonjour, merci pour votre message.",
            candidate_replies=(
                "Bonjour, merci pour votre message.",
                "Bonjour, merci pour votre interet.",
            ),
        )

        handler = OpenClawCommandHandler(
            generate_reply_callable=lambda message_id: (
                self.assertEqual(message_id, "msg-1") or draft
            ),
            start_reply_confirmation_callable=lambda _: _Confirmation(state="pending"),
            is_reply_ready_callable=lambda _: False,
        )
        text = handler.handle(f"{COMMAND_NAME} reply --message-id msg-1")

        self.assertIn("回复草稿与确认状态", text)
        self.assertIn("confirmation_state: pending", text)
        self.assertIn("ready_for_send: false", text)
        self.assertIn("alternative_candidates", text)
        self.assertIn("does not send messages", text)

    def test_reply_entry_requires_message_id(self) -> None:
        text = OpenClawCommandHandler().handle(f"{COMMAND_NAME} reply")
        self.assertIn("reply 动作需要 `--message-id`", text)

    def test_reply_entry_rejects_query_and_non_default_limit(self) -> None:
        handler = OpenClawCommandHandler(
            generate_reply_callable=lambda _: object(),
            start_reply_confirmation_callable=lambda _: object(),
            is_reply_ready_callable=lambda _: False,
        )

        query_error = handler.handle(
            f"{COMMAND_NAME} reply --message-id msg-1 --query visale"
        )
        self.assertIn("reply 动作不支持 `--query`", query_error)

        limit_error = handler.handle(
            f"{COMMAND_NAME} reply --message-id msg-1 --limit 2"
        )
        self.assertIn("reply 动作不支持 `--limit`", limit_error)

    def test_check_entry_rejects_dry_run(self) -> None:
        handler = OpenClawCommandHandler(briefing_callable=lambda **_: "SHOULD_NOT_RUN")
        text = handler.handle(f"{COMMAND_NAME} check --dry-run")
        self.assertIn("check 动作暂不支持 `--dry-run`", text)

    def test_invalid_command_returns_parse_guidance(self) -> None:
        text = OpenClawCommandHandler().handle("/wrong-command check")

        self.assertIn("只支持命令", text)
        self.assertIn(f"`{COMMAND_NAME} --help`", text)


if __name__ == "__main__":
    unittest.main()
