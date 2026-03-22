from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from importlib import import_module
import re
from typing import Any

try:
    _bs4 = import_module("bs4")
except ModuleNotFoundError:
    _bs4 = None


SENDER_SELECTORS: tuple[str, ...] = (
    "[data-qa-id*='sender']",
    "[data-testid*='sender']",
    "[class*='sender']",
    "[class*='author']",
    "[class*='name']",
    "header strong",
    "strong",
    # Leboncoin specific: sender name in message thread
    "[data-qa-id='message-bubble'] + p + div a",
    "a[href*='/messages/'] p:first-child",
)

TIMESTAMP_SELECTORS: tuple[str, ...] = (
    "time",
    "[data-qa-id*='date']",
    "[data-testid*='date']",
    "[class*='date']",
    "[class*='time']",
    # Leboncoin specific: timestamp after message bubble
    "[data-qa-id='message-bubble'] + p.time",
    "[data-qa-id='message-bubble'] + p[class*='time']",
    "p.mt-sm.text-small",
)

BODY_TEXT_SELECTORS: tuple[str, ...] = (
    "[data-qa-id*='message-text']",
    "[data-qa-id*='message-body']",
    "[data-testid*='message-text']",
    "[class*='messageText']",
    "[class*='message-body']",
    "[data-qa-id*='message-content'] p",
    "[data-testid*='message-content'] p",
    "main article p",
    "article p",
    # Leboncoin specific: message bubble content
    "[data-qa-id='message-bubble'] > div",
    "[data-qa-id='message-bubble']",
)

BODY_CONTAINER_SELECTORS: tuple[str, ...] = (
    "[data-qa-id*='message-content']",
    "[data-qa-id*='message-detail']",
    "[data-qa-id*='conversation-content']",
    "[data-testid*='message-content']",
    "[data-testid*='message-detail']",
    "[class*='messageContent']",
    "[class*='conversationContent']",
    "main article",
    "article",
    "main",
    "body",
)

NOISE_SELECTORS_FOR_BODY: tuple[str, ...] = SENDER_SELECTORS + TIMESTAMP_SELECTORS


@dataclass(frozen=True)
class ParsedMessageHtml:
    sender: str | None
    timestamp: str | None
    body_text: str | None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "sender": self.sender,
            "timestamp": self.timestamp,
            "body_text": self.body_text,
        }


def parse_message_html(raw_html: str | None) -> ParsedMessageHtml:
    html = (raw_html or "").strip()
    if not html:
        return ParsedMessageHtml(sender=None, timestamp=None, body_text=None)

    if _bs4 is not None:
        return _parse_with_beautifulsoup(html)
    return _parse_without_beautifulsoup(html)


def _parse_with_beautifulsoup(html: str) -> ParsedMessageHtml:
    if _bs4 is None:
        return _parse_without_beautifulsoup(html)

    soup = _bs4.BeautifulSoup(html, "html.parser")

    sender = _extract_first_text_with_selectors(soup, SENDER_SELECTORS)
    timestamp = _extract_timestamp_with_selectors(soup, TIMESTAMP_SELECTORS)
    body_text = _extract_body_text_with_selectors(soup)

    return ParsedMessageHtml(
        sender=sender,
        timestamp=timestamp,
        body_text=body_text,
    )


def _extract_first_text_with_selectors(
    soup: Any,
    selectors: tuple[str, ...],
) -> str | None:
    for selector in selectors:
        node = soup.select_one(selector)
        if node is None:
            continue
        text = _normalize_text(node.get_text(" ", strip=True))
        if text:
            return text
    return None


def _extract_timestamp_with_selectors(
    soup: Any,
    selectors: tuple[str, ...],
) -> str | None:
    for selector in selectors:
        node = soup.select_one(selector)
        if node is None:
            continue

        datetime_attr = _normalize_text(node.get("datetime", ""))
        if datetime_attr:
            return datetime_attr

        text = _normalize_text(node.get_text(" ", strip=True))
        if text:
            return text
    return None


def _extract_body_text_with_selectors(soup: Any) -> str | None:
    for selector in BODY_TEXT_SELECTORS:
        text = _extract_text_from_candidates(soup.select(selector))
        if text:
            return text

    for selector in BODY_CONTAINER_SELECTORS:
        text = _extract_text_from_candidates(soup.select(selector), strip_noise=True)
        if text:
            return text

    fallback_text = _normalize_text(soup.get_text(" ", strip=True))
    return fallback_text or None


def _extract_text_from_candidates(
    candidates: list[Any],
    *,
    strip_noise: bool = False,
) -> str | None:
    for candidate in candidates:
        if strip_noise:
            if _bs4 is None:
                text = _html_to_text(str(candidate))
                if text:
                    return text
                continue

            candidate_soup = _bs4.BeautifulSoup(str(candidate), "html.parser")
            for selector in NOISE_SELECTORS_FOR_BODY:
                for noise_node in candidate_soup.select(selector):
                    noise_node.decompose()
            for time_node in candidate_soup.find_all("time"):
                time_node.decompose()
            text = _normalize_text(candidate_soup.get_text(" ", strip=True))
        else:
            text = _normalize_text(candidate.get_text(" ", strip=True))

        if text:
            return text
    return None


class _PlainTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        normalized = _normalize_text(data)
        if normalized:
            self._parts.append(normalized)

    def as_text(self) -> str:
        return " ".join(self._parts).strip()


def _parse_without_beautifulsoup(html: str) -> ParsedMessageHtml:
    sender = _extract_first_by_regex(html, _SENDER_PATTERNS)
    timestamp = _extract_timestamp_by_regex(html)
    body_text = _extract_first_by_regex(html, _BODY_PATTERNS)

    if not body_text:
        body_text = _html_to_text(html)

    return ParsedMessageHtml(
        sender=sender,
        timestamp=timestamp,
        body_text=body_text or None,
    )


def _extract_timestamp_by_regex(html: str) -> str | None:
    datetime_match = re.search(
        r"<time[^>]*datetime=['\"]([^'\"]+)['\"][^>]*>",
        html,
        flags=re.IGNORECASE,
    )
    if datetime_match:
        value = _normalize_text(datetime_match.group(1))
        if value:
            return value

    return _extract_first_by_regex(html, _TIMESTAMP_PATTERNS)


def _extract_first_by_regex(
    html: str, patterns: tuple[re.Pattern[str], ...]
) -> str | None:
    for pattern in patterns:
        match = pattern.search(html)
        if match is None:
            continue
        text = _html_to_text(match.group(1))
        if text:
            return text
    return None


def _html_to_text(value: str) -> str:
    extractor = _PlainTextExtractor()
    extractor.feed(value)
    extractor.close()
    return _normalize_text(extractor.as_text())


def _normalize_text(value: str) -> str:
    return " ".join((value or "").split()).strip()


_SENDER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"<[^>]*(?:data-qa-id|data-testid|class)=['\"][^'\"]*(?:sender|author|name)[^'\"]*['\"][^>]*>(.*?)</[^>]+>",
        flags=re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"<strong[^>]*>(.*?)</strong>", flags=re.IGNORECASE | re.DOTALL),
)

_TIMESTAMP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"<time[^>]*>(.*?)</time>", flags=re.IGNORECASE | re.DOTALL),
    re.compile(
        r"<[^>]*(?:data-qa-id|data-testid|class)=['\"][^'\"]*(?:date|time)[^'\"]*['\"][^>]*>(.*?)</[^>]+>",
        flags=re.IGNORECASE | re.DOTALL,
    ),
)

_BODY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"<[^>]*(?:data-qa-id|data-testid|class)=['\"][^'\"]*(?:message-text|message-body|messagetext)[^'\"]*['\"][^>]*>(.*?)</[^>]+>",
        flags=re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"<p[^>]*>(.*?)</p>", flags=re.IGNORECASE | re.DOTALL),
    re.compile(r"<article[^>]*>(.*?)</article>", flags=re.IGNORECASE | re.DOTALL),
)
