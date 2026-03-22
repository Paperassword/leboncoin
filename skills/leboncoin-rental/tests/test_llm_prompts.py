from __future__ import annotations

import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_PROMPTS_PATH = Path(__file__).resolve().parents[1] / "src" / "llm" / "prompts.py"
_PROMPTS_SPEC = spec_from_file_location("llm_prompts", _PROMPTS_PATH)
if _PROMPTS_SPEC is None or _PROMPTS_SPEC.loader is None:
    raise RuntimeError("Unable to load prompt module for tests")
_PROMPTS_MODULE = module_from_spec(_PROMPTS_SPEC)
_PROMPTS_SPEC.loader.exec_module(_PROMPTS_MODULE)

RENTAL_MESSAGE_EXTRACTION_SYSTEM_PROMPT = (
    _PROMPTS_MODULE.RENTAL_MESSAGE_EXTRACTION_SYSTEM_PROMPT
)
build_rental_message_extraction_prompt = (
    _PROMPTS_MODULE.build_rental_message_extraction_prompt
)


class RentalPromptTests(unittest.TestCase):
    def test_system_prompt_contains_required_output_fields_and_missing_policy(
        self,
    ) -> None:
        required_tokens = [
            "property_listing",
            "name",
            "age",
            "gender",
            "work_school",
            "guarantor",
            "move_in_date",
            "rental_duration",
            '"not mentioned"',
            '"unknown"',
        ]

        for token in required_tokens:
            self.assertIn(token, RENTAL_MESSAGE_EXTRACTION_SYSTEM_PROMPT)

    def test_builder_includes_listing_context_and_message_and_json_shape(self) -> None:
        prompt = build_rental_message_extraction_prompt(
            message_text="Bonjour, je suis etudiant et j'ai un garant.",
            listing_context="Appartement T2 Lyon 69003",
        )

        self.assertIn("listing_context: Appartement T2 Lyon 69003", prompt)
        self.assertIn(
            "message_text: Bonjour, je suis etudiant et j'ai un garant.", prompt
        )
        self.assertIn(
            '{"property_listing":"","name":"","age":"","gender":"","work_school":"","guarantor":"","move_in_date":"","rental_duration":""}',
            prompt,
        )

    def test_builder_uses_not_mentioned_for_empty_listing_context(self) -> None:
        prompt = build_rental_message_extraction_prompt(
            message_text="Bonjour, disponible des maintenant.",
            listing_context=None,
        )

        self.assertIn("listing_context: not mentioned", prompt)


if __name__ == "__main__":
    unittest.main()
