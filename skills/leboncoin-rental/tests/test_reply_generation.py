from __future__ import annotations

import unittest
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_GENERATOR_PATH = (
    Path(__file__).resolve().parents[1] / "src" / "llm" / "reply_generator.py"
)
_GENERATOR_SPEC = spec_from_file_location("reply_generator", _GENERATOR_PATH)
if _GENERATOR_SPEC is None or _GENERATOR_SPEC.loader is None:
    raise RuntimeError("Unable to load reply generator module for tests")
_GENERATOR_MODULE = module_from_spec(_GENERATOR_SPEC)
sys.modules[_GENERATOR_SPEC.name] = _GENERATOR_MODULE
_GENERATOR_SPEC.loader.exec_module(_GENERATOR_MODULE)

generate_reply_candidates = _GENERATOR_MODULE.generate_reply_candidates
validate_reply_text = _GENERATOR_MODULE.validate_reply_text


class ReplyGenerationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.template = "{opening_line}\nMerci pour votre message concernant {property_listing}.\n{signature}"
        self.context = {
            "opening_line": "Bonjour Alice,",
            "property_listing": "Studio Lille centre",
            "signature": "Cordialement,",
        }

    def test_validate_reply_text_rejects_markdown_meta_and_non_french(self) -> None:
        invalid = "## Reply\nHere is your answer in English"
        result = validate_reply_text(invalid, max_lines=6, max_words=120)
        self.assertFalse(result.is_valid)
        self.assertIn("contains_markdown_or_meta", result.reasons)
        self.assertIn("not_french_like", result.reasons)

    def test_generate_reply_candidates_retries_until_valid_french_candidate(
        self,
    ) -> None:
        calls = {"count": 0}

        def flaky_generator(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                return {"reply": "Thanks for your message. I will call you soon."}
            if calls["count"] == 2:
                return {"reply": "- item 1\n- item 2"}
            return {
                "candidates": [
                    "Bonjour Alice, merci pour votre message concernant le studio. Cordialement,",
                    "Bonjour Alice, merci pour votre message. Je reste disponible pour une visite. Cordialement,",
                ]
            }

        result = generate_reply_candidates(
            template_content=self.template,
            context=self.context,
            generation_callable=flaky_generator,
            max_attempts=3,
            candidate_limit=2,
        )

        self.assertEqual(calls["count"], 3)
        self.assertFalse(result.used_fallback)
        self.assertEqual(result.attempts_used, 3)
        self.assertEqual(len(result.candidates), 2)
        self.assertTrue(result.candidates[0].startswith("Bonjour"))
        self.assertIn("Cordialement", result.candidates[0])

    def test_generate_reply_candidates_falls_back_after_retry_limit(self) -> None:
        def broken_generator(*args, **kwargs):
            raise RuntimeError("provider unavailable")

        result = generate_reply_candidates(
            template_content=self.template,
            context=self.context,
            generation_callable=broken_generator,
            max_attempts=3,
            candidate_limit=3,
        )

        self.assertTrue(result.used_fallback)
        self.assertGreaterEqual(len(result.candidates), 1)
        self.assertTrue(result.candidates[0].startswith("Bonjour Alice,"))
        self.assertIn("Cordialement", result.candidates[0])


if __name__ == "__main__":
    unittest.main()
