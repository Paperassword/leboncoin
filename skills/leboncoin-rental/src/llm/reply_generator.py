from __future__ import annotations

import json
import re
from dataclasses import dataclass
from string import Formatter
from typing import Any, Callable, Mapping, Sequence

from src.llm.reply_prompts import (
    DEFAULT_REPLY_MAX_LINES,
    DEFAULT_REPLY_MAX_WORDS,
    build_french_reply_generation_prompt,
)

ReplyGenerationCallable = Callable[..., Any]

DEFAULT_REPLY_MAX_ATTEMPTS = 3
DEFAULT_REPLY_CANDIDATE_LIMIT = 3

_COMMON_FRENCH_WORDS = {
    "a",
    "ai",
    "au",
    "avec",
    "bonjour",
    "bonsoir",
    "car",
    "ce",
    "cela",
    "concernant",
    "cordialement",
    "de",
    "des",
    "dans",
    "du",
    "est",
    "et",
    "je",
    "la",
    "le",
    "les",
    "merci",
    "mon",
    "nous",
    "ou",
    "pour",
    "propose",
    "reste",
    "suis",
    "sur",
    "un",
    "une",
    "votre",
    "vous",
}

_MARKDOWN_OR_META_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"```"),
    re.compile(r"^\s{0,3}(?:[-*]|\d+[.)]|#{1,6})\s+", flags=re.IGNORECASE),
    re.compile(r"\|.+\|"),
    re.compile(
        r"^\s*(?:voici|bien\s+sur|certainement|reponse|réponse|output|explication)\b",
        flags=re.IGNORECASE,
    ),
)

_DEFAULT_FALLBACK_REPLY = (
    "Bonjour,\n\n"
    "Merci pour votre message. Je reste disponible pour organiser un echange ou une visite.\n\n"
    "Cordialement,"
)


@dataclass(frozen=True)
class ReplyValidationResult:
    is_valid: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ReplyGenerationResult:
    prompt: str
    candidates: tuple[str, ...]
    attempts_used: int
    used_fallback: bool
    rejected_candidates: tuple[str, ...]


def generate_reply_candidates(
    *,
    template_content: str,
    context: Mapping[str, str],
    generation_callable: ReplyGenerationCallable | None = None,
    max_attempts: int = DEFAULT_REPLY_MAX_ATTEMPTS,
    candidate_limit: int = DEFAULT_REPLY_CANDIDATE_LIMIT,
    max_lines: int = DEFAULT_REPLY_MAX_LINES,
    max_words: int = DEFAULT_REPLY_MAX_WORDS,
) -> ReplyGenerationResult:
    bounded_attempts = max(1, max_attempts)
    bounded_candidates = max(1, candidate_limit)
    prompt = build_french_reply_generation_prompt(
        template_content=template_content,
        context=context,
        max_lines=max_lines,
        max_words=max_words,
    )

    accepted: list[str] = []
    rejected: list[str] = []

    if generation_callable is not None:
        for _ in range(bounded_attempts):
            output = _invoke_generation_callable(generation_callable, prompt)
            for candidate in _coerce_reply_candidates(output):
                if candidate in accepted:
                    continue
                validation = validate_reply_text(
                    candidate,
                    max_lines=max_lines,
                    max_words=max_words,
                )
                if validation.is_valid:
                    accepted.append(candidate)
                    if len(accepted) >= bounded_candidates:
                        return ReplyGenerationResult(
                            prompt=prompt,
                            candidates=tuple(accepted[:bounded_candidates]),
                            attempts_used=bounded_attempts,
                            used_fallback=False,
                            rejected_candidates=tuple(rejected),
                        )
                else:
                    rejected.append(candidate)

        if accepted:
            return ReplyGenerationResult(
                prompt=prompt,
                candidates=tuple(accepted[:bounded_candidates]),
                attempts_used=bounded_attempts,
                used_fallback=False,
                rejected_candidates=tuple(rejected),
            )

    fallback_candidates = (
        _render_template(template_content, context),
        _DEFAULT_FALLBACK_REPLY,
    )
    for fallback_candidate in fallback_candidates:
        if not fallback_candidate or fallback_candidate in accepted:
            continue
        validation = validate_reply_text(
            fallback_candidate,
            max_lines=max_lines,
            max_words=max_words,
        )
        if validation.is_valid:
            accepted.append(fallback_candidate)
        else:
            rejected.append(fallback_candidate)
        if len(accepted) >= bounded_candidates:
            break

    if not accepted:
        accepted.append(_DEFAULT_FALLBACK_REPLY)

    return ReplyGenerationResult(
        prompt=prompt,
        candidates=tuple(accepted[:bounded_candidates]),
        attempts_used=bounded_attempts,
        used_fallback=True,
        rejected_candidates=tuple(rejected),
    )


def validate_reply_text(
    reply_text: str,
    *,
    max_lines: int = DEFAULT_REPLY_MAX_LINES,
    max_words: int = DEFAULT_REPLY_MAX_WORDS,
) -> ReplyValidationResult:
    normalized = _normalize_candidate(reply_text)
    reasons: list[str] = []

    if not normalized:
        reasons.append("empty")
        return ReplyValidationResult(is_valid=False, reasons=tuple(reasons))

    lines = [line for line in normalized.splitlines() if line.strip()]
    words = re.findall(r"[A-Za-zÀ-ÿ0-9']+", normalized)

    if len(lines) > max(1, max_lines):
        reasons.append("too_many_lines")
    if len(words) > max(1, max_words):
        reasons.append("too_many_words")
    if "{" in normalized or "}" in normalized:
        reasons.append("contains_template_placeholders")
    if _contains_markdown_or_meta(normalized):
        reasons.append("contains_markdown_or_meta")
    if not _looks_like_french(normalized):
        reasons.append("not_french_like")

    return ReplyValidationResult(is_valid=not reasons, reasons=tuple(reasons))


def _invoke_generation_callable(
    generation_callable: ReplyGenerationCallable,
    prompt: str,
) -> Any:
    try:
        return generation_callable(prompt=prompt, response_model=dict)
    except TypeError:
        try:
            return generation_callable(prompt)
        except Exception:
            return None
    except Exception:
        return None


def _coerce_reply_candidates(output: Any) -> tuple[str, ...]:
    candidates = _collect_reply_candidates(output)
    unique: list[str] = []
    for candidate in candidates:
        normalized = _normalize_candidate(candidate)
        if not normalized or normalized in unique:
            continue
        unique.append(normalized)
    return tuple(unique)


def _collect_reply_candidates(output: Any) -> list[str]:
    if output is None:
        return []

    if isinstance(output, str):
        normalized = output.strip()
        if not normalized:
            return []

        try:
            parsed = json.loads(normalized)
        except json.JSONDecodeError:
            return [normalized]
        return _collect_reply_candidates(parsed)

    if isinstance(output, Mapping):
        list_keys = ("replies", "candidates", "drafts", "options")
        singular_keys = ("reply", "reply_text", "content", "text")

        collected: list[str] = []
        for key in list_keys:
            if key not in output:
                continue
            collected.extend(_collect_reply_candidates(output.get(key)))
        for key in singular_keys:
            if key not in output:
                continue
            collected.extend(_collect_reply_candidates(output.get(key)))
        return collected

    if isinstance(output, Sequence) and not isinstance(output, (bytes, bytearray)):
        collected: list[str] = []
        for item in output:
            collected.extend(_collect_reply_candidates(item))
        return collected

    return []


def _render_template(template: str, context: Mapping[str, str]) -> str:
    placeholders = {
        field_name for _, field_name, _, _ in Formatter().parse(template) if field_name
    }
    merged = {key: (value or "") for key, value in context.items()}
    for placeholder in placeholders:
        merged.setdefault(placeholder, "")

    rendered = template.format_map(merged)
    lines = [line.rstrip() for line in rendered.splitlines()]
    compact = "\n".join(line for line in lines if line.strip())
    return compact.strip()


def _normalize_candidate(value: str) -> str:
    lines = [line.rstrip() for line in str(value).splitlines()]
    compact = "\n".join(line for line in lines if line.strip())
    return compact.strip()


def _contains_markdown_or_meta(text: str) -> bool:
    lines = text.splitlines() or [text]
    for line in lines:
        for pattern in _MARKDOWN_OR_META_PATTERNS:
            if pattern.search(line):
                return True
    return False


def _looks_like_french(text: str) -> bool:
    lowered = text.lower()
    if any(marker in lowered for marker in ("bonjour", "bonsoir", "cordialement")):
        return True
    if re.search(r"[àâçéèêëîïôûùüÿœæ]", lowered):
        return True

    tokens = re.findall(r"[a-zà-ÿ']+", lowered)
    if len(tokens) < 4:
        return False

    common_count = sum(1 for token in tokens if token in _COMMON_FRENCH_WORDS)
    return common_count >= 2
