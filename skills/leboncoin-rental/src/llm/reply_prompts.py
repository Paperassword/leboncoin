from __future__ import annotations

from typing import Mapping

DEFAULT_REPLY_MAX_LINES = 6
DEFAULT_REPLY_MAX_WORDS = 120

REPLY_CONTEXT_PLACEHOLDERS: tuple[str, ...] = (
    "opening_line",
    "name",
    "salutation_name",
    "property",
    "property_listing",
    "date",
    "profile_line",
    "move_in_line",
    "message_summary",
    "property_details",
    "conversation_context",
    "signature",
)

FRENCH_REPLY_GENERATION_SYSTEM_PROMPT = """You write French landlord-side rental replies.

Tone guidance:
- Stay polite, concise, and professional.
- Keep a friendly and neutral tone.
- Focus on practical next steps.

Output constraints:
1) Return only the final reply text in French.
2) Plain text only. No markdown, bullets, JSON, or commentary.
3) Do not invent details that are not in template or context.
4) Keep it short: at most {max_lines} lines and {max_words} words.
5) Include a courteous greeting and closing.
"""


def build_french_reply_generation_prompt(
    *,
    template_content: str,
    context: Mapping[str, str],
    max_lines: int = DEFAULT_REPLY_MAX_LINES,
    max_words: int = DEFAULT_REPLY_MAX_WORDS,
) -> str:
    ordered_context = sorted(context)
    context_lines = [f"- {key}: {context[key]}" for key in ordered_context]
    context_block = (
        "\n".join(context_lines) if context_lines else "- (no context provided)"
    )
    placeholders = ", ".join(f"{{{key}}}" for key in REPLY_CONTEXT_PLACEHOLDERS)
    system_prompt = FRENCH_REPLY_GENERATION_SYSTEM_PROMPT.format(
        max_lines=max_lines,
        max_words=max_words,
    )

    return (
        f"{system_prompt}\n"
        "Template body:\n"
        f"{template_content.strip()}\n\n"
        "Context placeholders to consider:\n"
        f"{placeholders}\n\n"
        "Injected context values:\n"
        f"{context_block}\n\n"
        "Return only the final French landlord reply text."
    )
