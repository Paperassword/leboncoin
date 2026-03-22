from __future__ import annotations

import unittest
from typing import Callable, Sequence

from src.sources.leboncoin import LeboncoinLoginError, LeboncoinSource


class _StubNode:
    def __init__(
        self,
        *,
        attrs: dict[str, str] | None = None,
        click_cb: Callable[[], None] | None = None,
    ) -> None:
        self._attrs = attrs or {}
        self._click_cb = click_cb
        self.first = self

    def count(self) -> int:
        return 1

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


class _StubFrame:
    def __init__(self, *, url: str, html: str) -> None:
        self.url = url
        self._html = html

    def content(self) -> str:
        return self._html


class _StubConversationItem:
    def __init__(
        self,
        *,
        message_id: str,
        page: "_StubPage",
    ) -> None:
        self._message_id = message_id
        self._page = page
        self.first = self

    def click(self) -> None:
        self._page.open_message(self._message_id)

    def locator(self, selector: str) -> _StubCollection:
        if selector in {
            "a[href*='/messages']",
            "a[href*='/messagerie']",
            "a[href*='/messaging']",
        }:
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
        items: list[_StubConversationItem],
        message_detail_html: dict[str, str],
        frame_detail_html: dict[str, list[_StubFrame]] | None = None,
    ) -> None:
        self.url = "https://www.leboncoin.fr/messages"
        self._items = items
        self._message_detail_html = message_detail_html
        self._frame_detail_html = frame_detail_html or {}
        self._current_html = "<main>inbox</main>"
        self.frames: list[_StubFrame] = []
        self.opened_message_ids: list[str] = []

    def open_message(self, message_id: str) -> None:
        self.opened_message_ids.append(message_id)
        self.url = f"https://www.leboncoin.fr/messages/conversation/{message_id}"
        self._current_html = self._message_detail_html[message_id]
        self.frames = list(self._frame_detail_html.get(message_id, []))

    def content(self) -> str:
        return self._current_html

    def wait_for_timeout(self, timeout_ms: int) -> None:
        _ = timeout_ms

    def locator(self, selector: str) -> _StubCollection:
        if selector == "[data-qa-id*='conversation']":
            return _StubCollection(list(self._items))
        if selector == "[data-qa-id*='message-content']" and self.opened_message_ids:
            return _StubCollection([_StubNode()])
        return _StubCollection([])


class _SourceForOpenMessageTests(LeboncoinSource):
    def __init__(self, page: _StubPage) -> None:
        super().__init__()
        self._stub_page = page
        self.connect_calls = 0
        self.navigate_calls = 0

    def connect(self) -> None:
        self.connect_calls += 1
        self._page = self._stub_page

    def navigate_to_messages(self) -> str:
        self.navigate_calls += 1
        return "https://www.leboncoin.fr/messages"


class OpenMessageTests(unittest.TestCase):
    def test_open_message_selects_matching_item_and_returns_detail_html(self) -> None:
        page = _StubPage(
            items=[],
            message_detail_html={
                "msg-1": "<main><section data-qa-id='message-content'>first</section></main>",
                "msg-2": "<main><section data-qa-id='message-content'>second</section></main>",
            },
        )
        page._items.extend(
            [
                _StubConversationItem(message_id="msg-1", page=page),
                _StubConversationItem(message_id="msg-2", page=page),
            ]
        )

        source = _SourceForOpenMessageTests(page)

        html = source.open_message("msg-2")

        self.assertEqual(source.connect_calls, 1)
        self.assertEqual(source.navigate_calls, 1)
        self.assertEqual(page.opened_message_ids, ["msg-2"])
        self.assertEqual(
            html,
            "<main><section data-qa-id='message-content'>second</section></main>",
        )

    def test_open_message_includes_frame_html_in_snapshot(self) -> None:
        page = _StubPage(
            items=[],
            message_detail_html={
                "msg-1": "<main><section data-qa-id='message-content'>body</section></main>",
            },
            frame_detail_html={
                "msg-1": [
                    _StubFrame(
                        url="https://www.leboncoin.fr/messages/frame/1",
                        html="<div>iframe message details</div>",
                    )
                ]
            },
        )
        page._items.append(_StubConversationItem(message_id="msg-1", page=page))

        source = _SourceForOpenMessageTests(page)

        html = source.open_message("msg-1")

        self.assertIn(
            "<main><section data-qa-id='message-content'>body</section></main>", html
        )
        self.assertIn(
            "<!-- frame:https://www.leboncoin.fr/messages/frame/1 -->",
            html,
        )
        self.assertIn("<div>iframe message details</div>", html)

    def test_open_message_raises_if_target_id_not_found(self) -> None:
        page = _StubPage(
            items=[],
            message_detail_html={
                "msg-1": "<main><section data-qa-id='message-content'>first</section></main>",
            },
        )
        page._items.append(_StubConversationItem(message_id="msg-1", page=page))
        source = _SourceForOpenMessageTests(page)

        with self.assertRaises(LeboncoinLoginError):
            source.open_message("missing-id")


if __name__ == "__main__":
    unittest.main()
