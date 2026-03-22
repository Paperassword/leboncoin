from __future__ import annotations

import argparse
import shlex
from dataclasses import dataclass
from typing import Any, Callable, Mapping, NoReturn

COMMAND_NAME = "/leboncoin-rental"
DEFAULT_LIMIT = 5
MAX_LIMIT = 50
SUPPORTED_ACTIONS = ("briefing", "check", "reply", "help")
SUPPORTED_OUTPUTS = ("text", "markdown")


class CommandParseError(ValueError):
    pass


@dataclass(frozen=True)
class OpenClawCommandOptions:
    action: str
    limit: int
    message_id: str | None
    query: str | None
    output: str
    dry_run: bool


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise CommandParseError(message)


def parse_command_options(command_text: str) -> OpenClawCommandOptions:
    parser = _build_parser()
    try:
        tokens = _tokenize_command(command_text)
    except CommandParseError as exc:
        raise CommandParseError(_friendly_parse_error(str(exc))) from exc

    try:
        parsed = parser.parse_args(tokens)
    except CommandParseError as exc:
        raise CommandParseError(_friendly_parse_error(str(exc))) from exc

    action = parsed.action
    if parsed.show_help:
        action = "help"

    query = parsed.query.strip() if isinstance(parsed.query, str) else None
    if query == "":
        query = None

    message_id = (
        parsed.message_id.strip() if isinstance(parsed.message_id, str) else None
    )
    if message_id == "":
        message_id = None

    return OpenClawCommandOptions(
        action=action,
        limit=parsed.limit,
        message_id=message_id,
        query=query,
        output=parsed.output,
        dry_run=parsed.dry_run,
    )


def format_help_text() -> str:
    return "\n".join(
        [
            "Leboncoin Rental 命令说明",
            f"- 用法: {COMMAND_NAME} [briefing|check|reply|help] [选项]",
            "- 常用动作:",
            "  - briefing: 检查未读消息并输出结构化简报",
            "  - check: 执行未读消息检查，可附带本地消息检索",
            "  - reply: 生成指定消息的法语回复草稿与确认状态",
            "- 通用选项:",
            f"  - --limit N: 限制处理数量，默认 {DEFAULT_LIMIT}，范围 1-{MAX_LIMIT}",
            "  - --message-id ID: 指定消息 id",
            "  - --query TEXT: 传入检索/筛选语句",
            "  - --output text|markdown: 输出文本格式",
            "  - --dry-run: 仅预览，不执行后续动作",
        ]
    )


def _build_parser() -> _ArgumentParser:
    parser = _ArgumentParser(prog=COMMAND_NAME, add_help=False)
    parser.add_argument(
        "action", nargs="?", default="briefing", choices=SUPPORTED_ACTIONS
    )
    parser.add_argument("--help", action="store_true", dest="show_help")
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        choices=range(1, MAX_LIMIT + 1),
    )
    parser.add_argument("--message-id", default=None)
    parser.add_argument("--query", default=None)
    parser.add_argument("--output", default="text", choices=SUPPORTED_OUTPUTS)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def _tokenize_command(command_text: str) -> list[str]:
    normalized = (command_text or "").strip()
    if not normalized:
        return []

    try:
        tokens = shlex.split(normalized)
    except ValueError as exc:
        raise CommandParseError(_friendly_parse_error(str(exc))) from exc

    if tokens and tokens[0] == COMMAND_NAME:
        return tokens[1:]

    if tokens and tokens[0].startswith("/") and tokens[0] != COMMAND_NAME:
        raise CommandParseError(f"只支持命令 {COMMAND_NAME}，收到: {tokens[0]}")

    return tokens


def _friendly_parse_error(message: str) -> str:
    return f"命令解析失败: {message}。 输入 `{COMMAND_NAME} --help` 查看用法。"


ActionHandler = Callable[[OpenClawCommandOptions], str]


BriefingCallable = Callable[..., str]
KeywordSearchCallable = Callable[..., list[Any]]
GenerateReplyCallable = Callable[..., Any]
StartReplyConfirmationCallable = Callable[[Any], Any]
IsReplyReadyCallable = Callable[[Any], bool]


class OpenClawCommandHandler:
    def __init__(
        self,
        action_handlers: Mapping[str, ActionHandler] | None = None,
        briefing_callable: BriefingCallable | None = None,
        keyword_search_callable: KeywordSearchCallable | None = None,
        generate_reply_callable: GenerateReplyCallable | None = None,
        start_reply_confirmation_callable: StartReplyConfirmationCallable | None = None,
        is_reply_ready_callable: IsReplyReadyCallable | None = None,
    ) -> None:
        if briefing_callable is None:
            from ..services.briefing_service import check_unread_messages_with_briefing

            briefing_callable = check_unread_messages_with_briefing
        if keyword_search_callable is None:
            from ..storage.fts import keyword_search

            keyword_search_callable = keyword_search
        if generate_reply_callable is None:
            from ..services.reply_service import generate_reply

            generate_reply_callable = generate_reply
        if start_reply_confirmation_callable is None:
            from ..services.reply_service import start_reply_confirmation

            start_reply_confirmation_callable = start_reply_confirmation
        if is_reply_ready_callable is None:
            from ..services.reply_service import is_reply_ready_for_send

            is_reply_ready_callable = is_reply_ready_for_send

        self._briefing_callable = briefing_callable
        self._keyword_search_callable = keyword_search_callable
        self._generate_reply_callable = generate_reply_callable
        self._start_reply_confirmation_callable = start_reply_confirmation_callable
        self._is_reply_ready_callable = is_reply_ready_callable

        self._action_handlers: dict[str, ActionHandler] = {
            "help": self._handle_help,
            "briefing": self._handle_briefing_entry,
            "check": self._handle_check_entry,
            "reply": self._handle_reply_entry,
        }
        if action_handlers:
            self._action_handlers.update(action_handlers)

    def handle(self, command_text: str) -> str:
        try:
            options = parse_command_options(command_text)
        except CommandParseError as exc:
            return str(exc)

        validation_error = _validate_action_options(options)
        if validation_error:
            return "\n".join([validation_error, _render_options_summary(options)])

        handler = self._action_handlers.get(options.action)
        if handler is None:
            return _friendly_parse_error(f"不支持动作: {options.action}")
        return handler(options)

    def _handle_help(self, _options: OpenClawCommandOptions) -> str:
        return format_help_text()

    def _handle_briefing_entry(self, options: OpenClawCommandOptions) -> str:
        try:
            briefing = self._briefing_callable(
                limit=options.limit,
                listing_context=options.query,
            )
        except Exception as exc:
            return "\n".join(
                [
                    "未能完成消息简报生成。",
                    f"错误: {exc}",
                    _render_options_summary(options),
                ]
            )

        return self._render_real_action_output(
            title="未读消息简报已生成",
            body=briefing,
            options=options,
        )

    def _handle_check_entry(self, options: OpenClawCommandOptions) -> str:
        try:
            briefing = self._briefing_callable(
                limit=options.limit,
                listing_context=options.query,
            )
        except Exception as exc:
            return "\n".join(
                [
                    "未能完成未读消息检查。",
                    f"错误: {exc}",
                    _render_options_summary(options),
                ]
            )

        sections = [briefing]
        if options.query:
            sections.append(self._render_query_matches(options.query, options.limit))

        return self._render_real_action_output(
            title="未读消息检查已完成",
            body="\n\n".join(section for section in sections if section.strip()),
            options=options,
        )

    def _handle_reply_entry(self, options: OpenClawCommandOptions) -> str:
        if not options.message_id:
            return "\n".join(
                [
                    "reply 动作需要 `--message-id`。",
                    f"示例: `{COMMAND_NAME} reply --message-id <ID>`",
                    _render_options_summary(options),
                ]
            )

        try:
            draft = self._generate_reply_callable(options.message_id)
            if options.dry_run:
                confirmation = _DryRunConfirmation()
                ready_for_send = False
            else:
                confirmation = self._start_reply_confirmation_callable(draft)
                ready_for_send = self._is_reply_ready_callable(confirmation)
        except Exception as exc:
            return "\n".join(
                [
                    "未能生成回复草稿。",
                    f"错误: {exc}",
                    _render_options_summary(options),
                ]
            )

        body = self._render_reply_draft(
            draft=draft,
            confirmation=confirmation,
            ready_for_send=ready_for_send,
            dry_run=options.dry_run,
        )

        return self._render_real_action_output(
            title="回复草稿与确认状态",
            body=body,
            options=options,
        )

    def _render_real_action_output(
        self,
        *,
        title: str,
        body: str,
        options: OpenClawCommandOptions,
    ) -> str:
        if options.output == "markdown":
            return "\n".join(
                [
                    f"## {title}",
                    "",
                    "### 参数预览",
                    _render_options_summary(options, markdown=True),
                    "",
                    body,
                ]
            )

        return "\n".join(
            [
                title,
                _render_options_summary(options),
                "",
                body,
            ]
        )

    def _render_query_matches(self, query: str, limit: int) -> str:
        normalized_query = query.strip()
        if not normalized_query:
            return ""

        try:
            matches = self._keyword_search_callable(normalized_query, limit=limit)
        except Exception as exc:
            return f"本地检索失败: {exc}"

        if not matches:
            return f"本地检索: 未找到与 `{normalized_query}` 相关的历史消息。"

        lines = [f"本地检索结果（query={normalized_query}）:"]
        for index, item in enumerate(matches, start=1):
            message = getattr(item, "message", None)
            message_id = getattr(message, "id", "unknown")
            sender = getattr(message, "sender_name", None) or "未知发送者"
            lines.append(f"- [{index}] message_id={message_id} sender={sender}")
        return "\n".join(lines)

    def _render_reply_draft(
        self,
        *,
        draft: Any,
        confirmation: Any,
        ready_for_send: bool,
        dry_run: bool,
    ) -> str:
        candidate_replies = tuple(getattr(draft, "candidate_replies", ()) or ())
        lines = [
            f"- message_id: {getattr(draft, 'message_id', 'unknown')}",
            f"- thread_id: {getattr(draft, 'thread_id', 'unknown') or 'unknown'}",
            f"- template: {getattr(draft, 'template_key', 'unknown')} ({getattr(draft, 'template_source', 'unknown')})",
            f"- confirmation_state: {getattr(confirmation, 'state', 'unknown')}",
            f"- ready_for_send: {str(ready_for_send).lower()}",
            f"- dry_run: {str(dry_run).lower()}",
            "- draft_reply:",
            str(getattr(draft, "reply_text", "")).strip() or "(empty)",
        ]

        if len(candidate_replies) > 1:
            lines.append("- alternative_candidates:")
            for index, text in enumerate(candidate_replies[1:], start=2):
                lines.append(f"  [{index}] {text}")

        lines.extend(
            [
                "- next_step: use confirmation flow to confirm/edit/cancel before explicit send_reply().",
                "- safety: this command only drafts and reports state; it does not send messages.",
            ]
        )
        return "\n".join(lines)


@dataclass(frozen=True)
class _DryRunConfirmation:
    state: str = "dry_run_skipped"


def _render_options_summary(
    options: OpenClawCommandOptions, *, markdown: bool = False
) -> str:
    bullet_prefix = "-" if markdown else "-"
    return "\n".join(
        [
            "参数预览:" if not markdown else "",
            f"{bullet_prefix} action: {options.action}",
            f"{bullet_prefix} limit: {options.limit}",
            f"{bullet_prefix} message_id: {options.message_id or '未提供'}",
            f"{bullet_prefix} query: {options.query or '未提供'}",
            f"{bullet_prefix} output: {options.output}",
            f"{bullet_prefix} dry_run: {str(options.dry_run).lower()}",
        ]
    ).strip()


def _validate_action_options(options: OpenClawCommandOptions) -> str | None:
    if options.action in {"briefing", "check"}:
        if options.message_id:
            return f"{options.action} 动作不支持 `--message-id`。"
        if options.dry_run:
            return f"{options.action} 动作暂不支持 `--dry-run`。"

    if options.action == "reply":
        if options.query:
            return "reply 动作不支持 `--query`。"
        if options.limit != DEFAULT_LIMIT:
            return f"reply 动作不支持 `--limit`，请使用默认值 {DEFAULT_LIMIT}。"

    return None


def handle_openclaw_command(command_text: str) -> str:
    return OpenClawCommandHandler().handle(command_text)
