from __future__ import annotations

import unittest
from typing import Callable, Sequence

from src.sources.leboncoin import (
    LeboncoinLoginError,
    LeboncoinManualInterventionRequired,
    LeboncoinSource,
)


class _StubNode:
    def __init__(
        self,
        *,
        attrs: dict[str, str] | None = None,
        fill_cb: Callable[[str], None] | None = None,
        click_cb: Callable[[], None] | None = None,
    ) -> None:
        self._attrs = attrs or {}
        self._fill_cb = fill_cb
        self._click_cb = click_cb
        self.first = self

    def count(self) -> int:
        return 1

    def fill(self, value: str) -> None:
        if self._fill_cb is not None:
            self._fill_cb(value)

    def click(self) -> None:
        if self._click_cb is not None:
            self._click_cb()

    def get_attribute(self, name: str) -> str | None:
        return self._attrs.get(name)


class _StubEmptyNode(_StubNode):
    def __init__(self) -> None:
        super().__init__()

    def count(self) -> int:
        return 0


class _StubCollection:
    def __init__(self, nodes: Sequence[object]) -> None:
        self._nodes = list(nodes)
        self.first = self._nodes[0] if self._nodes else _StubEmptyNode()

    def count(self) -> int:
        return len(self._nodes)

    def nth(self, index: int) -> object:
        return self._nodes[index]


class _StubConversationItem:
    def __init__(self, *, message_id: str, page: "_StubPage") -> None:
        self._message_id = message_id
        self._page = page
        self.first = self

    def click(self) -> None:
        self._page.open_message(self._message_id)

    def locator(self, selector: str) -> _StubCollection:
        if selector == "a[href*='/messages']":
            return _StubCollection(
                [
                    _StubNode(
                        attrs={"href": f"/messages/conversation/{self._message_id}"},
                        click_cb=self.click,
                    )
                ]
            )
        return _StubCollection([])

    def get_attribute(self, name: str) -> str | None:
        if name == "data-message-id":
            return self._message_id
        if name == "data-thread-id":
            return self._message_id
        return None


class _StubPage:
    def __init__(
        self,
        *,
        with_composer: bool = True,
        with_send_button: bool = True,
        append_reply_to_html_on_send: bool = True,
    ) -> None:
        self.url = "https://www.leboncoin.fr/messages"
        self.frames: list[object] = []
        self._with_composer = with_composer
        self._with_send_button = with_send_button
        self._append_reply_to_html_on_send = append_reply_to_html_on_send
        self._reply_input_value = ""
        self._current_html = "<main>inbox</main>"
        self._sent_items: list[_StubNode] = []

        self._items = [_StubConversationItem(message_id="msg-1", page=self)]

    def open_message(self, message_id: str) -> None:
        self.url = f"https://www.leboncoin.fr/messages/conversation/{message_id}"
        self._current_html = (
            "<main><section data-qa-id='message-content'>thread</section></main>"
        )

    def content(self) -> str:
        return self._current_html

    def wait_for_timeout(self, timeout_ms: int) -> None:
        _ = timeout_ms

    def _set_reply_value(self, value: str) -> None:
        self._reply_input_value = value

    def _click_send(self) -> None:
        if not self._append_reply_to_html_on_send:
            return
        if self._reply_input_value:
            self._current_html += (
                "<article data-qa-id='message-item' "
                "data-message-id='reply-1'>"
                f"{self._reply_input_value}"
                "</article>"
            )
            self._sent_items = [
                _StubNode(attrs={"data-message-id": "reply-1"}),
            ]

    def locator(self, selector: str) -> _StubCollection:
        if selector == "[data-qa-id*='conversation']":
            return _StubCollection(self._items)
        if (
            selector == "[data-qa-id*='message-content']"
            and "/conversation/" in self.url
        ):
            return _StubCollection([_StubNode()])

        if selector == "textarea" and self._with_composer:
            return _StubCollection([_StubNode(fill_cb=self._set_reply_value)])
        if selector == "button[type='submit']" and self._with_send_button:
            return _StubCollection([_StubNode(click_cb=self._click_send)])
        if selector == "[data-qa-id*='message-item']":
            return _StubCollection(self._sent_items)

        return _StubCollection([])


class _SourceForSendReplyTests(LeboncoinSource):
    def __init__(
        self,
        page: _StubPage,
        *,
        navigation_error: Exception | None = None,
    ) -> None:
        super().__init__()
        self._stub_page = page
        self._navigation_error = navigation_error

    def connect(self) -> None:
        self._page = self._stub_page

    def navigate_to_messages(self) -> str:
        if self._navigation_error is not None:
            raise self._navigation_error
        return "https://www.leboncoin.fr/messages"

    def detect_captcha(self, page: object) -> bool:
        _ = page
        return False


class SendReplyTests(unittest.TestCase):
    def test_send_reply_returns_sent_status_when_reply_appears(self) -> None:
        source = _SourceForSendReplyTests(_StubPage())

        result = source.send_reply("msg-1", "Bonjour, merci pour votre retour.")

        self.assertTrue(result.success)
        self.assertEqual(result.external_reply_id, "reply-1")
        self.assertIn("status=sent", result.details or "")
        self.assertIn("mode=explicit_send", result.details or "")

    def test_send_reply_returns_failure_when_reply_input_missing(self) -> None:
        source = _SourceForSendReplyTests(_StubPage(with_composer=False))

        result = source.send_reply("msg-1", "Bonjour")

        self.assertFalse(result.success)
        self.assertIn("status=reply_input_not_found", result.details or "")

    def test_send_reply_returns_failure_when_send_button_missing(self) -> None:
        source = _SourceForSendReplyTests(_StubPage(with_send_button=False))

        result = source.send_reply("msg-1", "Bonjour")

        self.assertFalse(result.success)
        self.assertIn("status=send_button_not_found", result.details or "")

    def test_send_reply_returns_auth_required_when_navigation_fails(self) -> None:
        source = _SourceForSendReplyTests(
            _StubPage(),
            navigation_error=LeboncoinLoginError("Call login() first"),
        )

        result = source.send_reply("msg-1", "Bonjour")

        self.assertFalse(result.success)
        self.assertIn("status=auth_required", result.details or "")
        self.assertIn("stage=open_message", result.details or "")

    def test_send_reply_returns_manual_intervention_required_on_challenge(self) -> None:
        source = _SourceForSendReplyTests(
            _StubPage(),
            navigation_error=LeboncoinManualInterventionRequired("OTP required"),
        )

        result = source.send_reply("msg-1", "Bonjour")

        self.assertFalse(result.success)
        self.assertIn("status=manual_intervention_required", result.details or "")
        self.assertIn("stage=open_message", result.details or "")

    def test_send_reply_returns_send_unconfirmed_when_no_post_send_signal(self) -> None:
        source = _SourceForSendReplyTests(
            _StubPage(append_reply_to_html_on_send=False),
        )

        result = source.send_reply("msg-1", "Bonjour")

        self.assertFalse(result.success)
        self.assertIn("status=send_unconfirmed", result.details or "")

    def test_send_reply_returns_setup_failed_on_unexpected_navigation_error(
        self,
    ) -> None:
        source = _SourceForSendReplyTests(
            _StubPage(),
            navigation_error=RuntimeError("playwright missing"),
        )

        result = source.send_reply("msg-1", "Bonjour")

        self.assertFalse(result.success)
        self.assertIn("status=send_setup_failed", result.details or "")


if __name__ == "__main__":
    unittest.main()
