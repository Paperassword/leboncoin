from __future__ import annotations

import unittest
from typing import Sequence

from src.sources.leboncoin import LeboncoinSource


class _StubNode:
    def __init__(self, *, text: str = "", attrs: dict[str, str] | None = None) -> None:
        self._text = text
        self._attrs = attrs or {}
        self.first = self

    def inner_text(self) -> str:
        return self._text

    def get_attribute(self, name: str) -> str | None:
        return self._attrs.get(name)

    def locator(self, selector: str) -> "_StubCollection":
        _ = selector
        return _StubCollection([])


class _StubCollection:
    def __init__(self, nodes: Sequence[object]) -> None:
        self._nodes = list(nodes)
        self.first = self._nodes[0] if self._nodes else _StubNode()

    def count(self) -> int:
        return len(self._nodes)

    def nth(self, index: int) -> object:
        return self._nodes[index]


class _StubConversationItem:
    def __init__(
        self,
        *,
        attrs: dict[str, str] | None = None,
        selector_nodes: dict[str, list[_StubNode]] | None = None,
    ) -> None:
        self._attrs = attrs or {}
        self._selector_nodes = selector_nodes or {}
        self.first = self

    def locator(self, selector: str) -> _StubCollection:
        return _StubCollection(self._selector_nodes.get(selector, []))

    def get_attribute(self, name: str) -> str | None:
        return self._attrs.get(name)


class _StubPage:
    def __init__(self, items: list[_StubConversationItem]) -> None:
        self._items = items

    def locator(self, selector: str) -> _StubCollection:
        if selector == "[data-qa-id*='conversation']":
            return _StubCollection(list(self._items))
        return _StubCollection([])


class _SourceForTests(LeboncoinSource):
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


class MessagePreviewFetchTests(unittest.TestCase):
    def test_fetch_unread_messages_filters_and_maps_preview_fields(self) -> None:
        unread_item = _StubConversationItem(
            attrs={"data-message-id": "msg-1", "data-thread-id": "thread-1"},
            selector_nodes={
                "[data-qa-id*='unread']": [_StubNode(text="unread")],
                "[data-qa-id*='sender']": [_StubNode(text="Alice")],
                "time": [
                    _StubNode(
                        text="today",
                        attrs={"datetime": "2026-03-16T09:00:00Z"},
                    )
                ],
                "[data-qa-id*='preview']": [_StubNode(text="Bonjour, est-ce dispo ?")],
                "a[href*='/messages']": [
                    _StubNode(attrs={"href": "/messages/conversation/thread-1"})
                ],
            },
        )
        read_item = _StubConversationItem(
            attrs={"data-message-id": "msg-2", "data-thread-id": "thread-2"},
            selector_nodes={
                "[data-qa-id*='sender']": [_StubNode(text="Bob")],
                "[data-qa-id*='preview']": [_StubNode(text="Merci")],
                "a[href*='/messages']": [
                    _StubNode(attrs={"href": "/messages/conversation/thread-2"})
                ],
            },
        )

        source = _SourceForTests(_StubPage([unread_item, read_item]))

        previews = source.fetch_unread_messages()

        self.assertEqual(source.connect_calls, 1)
        self.assertEqual(source.navigate_calls, 1)
        self.assertEqual(len(previews), 1)
        self.assertEqual(previews[0].message_id, "msg-1")
        self.assertEqual(previews[0].thread_id, "thread-1")
        self.assertEqual(previews[0].sender_name, "Alice")
        self.assertEqual(previews[0].preview_text, "Bonjour, est-ce dispo ?")
        self.assertEqual(
            previews[0].raw_payload.get("timestamp"), "2026-03-16T09:00:00Z"
        )
        self.assertTrue(previews[0].raw_payload.get("is_unread"))

    def test_fetch_unread_messages_returns_empty_list_for_empty_inbox(self) -> None:
        source = _SourceForTests(_StubPage([]))

        previews = source.fetch_unread_messages()

        self.assertEqual(previews, [])


if __name__ == "__main__":
    unittest.main()
