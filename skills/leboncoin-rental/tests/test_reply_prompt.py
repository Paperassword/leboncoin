from __future__ import annotations

import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_PROMPTS_PATH = Path(__file__).resolve().parents[1] / "src" / "llm" / "reply_prompts.py"
_PROMPTS_SPEC = spec_from_file_location("reply_prompts", _PROMPTS_PATH)
if _PROMPTS_SPEC is None or _PROMPTS_SPEC.loader is None:
    raise RuntimeError("Unable to load reply prompt module for tests")
_PROMPTS_MODULE = module_from_spec(_PROMPTS_SPEC)
_PROMPTS_SPEC.loader.exec_module(_PROMPTS_MODULE)

FRENCH_REPLY_GENERATION_SYSTEM_PROMPT = (
    _PROMPTS_MODULE.FRENCH_REPLY_GENERATION_SYSTEM_PROMPT
)
REPLY_CONTEXT_PLACEHOLDERS = _PROMPTS_MODULE.REPLY_CONTEXT_PLACEHOLDERS
build_french_reply_generation_prompt = (
    _PROMPTS_MODULE.build_french_reply_generation_prompt
)


class ReplyPromptTests(unittest.TestCase):
    def test_system_prompt_contains_tone_and_output_constraints(self) -> None:
        required_tokens = [
            "polite",
            "professional",
            "Return only the final reply text in French.",
            "Plain text only.",
            "No markdown",
            "Do not invent details",
            "at most {max_lines} lines and {max_words} words",
        ]

        for token in required_tokens:
            self.assertIn(token, FRENCH_REPLY_GENERATION_SYSTEM_PROMPT)

    def test_builder_includes_template_context_and_placeholder_section(self) -> None:
        prompt = build_french_reply_generation_prompt(
            template_content="Bonjour {name},\nMerci pour votre message concernant {property}.",
            context={
                "name": "Alice Martin",
                "property": "Studio Lille centre",
                "date": "2026-09-01",
                "message_summary": "Candidate available from September",
            },
            max_lines=5,
            max_words=90,
        )

        self.assertIn("Template body:", prompt)
        self.assertIn("Bonjour {name}", prompt)
        self.assertIn("Context placeholders to consider:", prompt)
        self.assertIn("{name}", prompt)
        self.assertIn("{property}", prompt)
        self.assertIn("Injected context values:", prompt)
        self.assertIn("- name: Alice Martin", prompt)
        self.assertIn("- property: Studio Lille centre", prompt)
        self.assertIn("at most 5 lines and 90 words", prompt)
        self.assertIn("Return only the final French landlord reply text.", prompt)

    def test_placeholder_list_contains_core_keys(self) -> None:
        for key in (
            "opening_line",
            "property_listing",
            "message_summary",
            "profile_line",
            "move_in_line",
            "signature",
            "property_details",
            "conversation_context",
        ):
            self.assertIn(key, REPLY_CONTEXT_PLACEHOLDERS)


if __name__ == "__main__":
    unittest.main()
