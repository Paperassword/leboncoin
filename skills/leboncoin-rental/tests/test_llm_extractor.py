from __future__ import annotations

import unittest

from src.llm import (
    ExtractionParseError,
    ExtractionValidationError,
    extract_renter_info,
)


class RentalMessageExtractorTests(unittest.TestCase):
    def test_extract_renter_info_uses_local_deterministic_path(self) -> None:
        text = (
            "Bonjour, je m'appelle Alice Martin. J'ai 27 ans, je suis femme et etudiante. "
            "J'ai un garant Visale et je peux emmenager le 2026-09-01 pour 12 mois."
        )

        result = extract_renter_info(text, listing_context="Studio Lille")

        self.assertEqual(result.name, "Alice Martin")
        self.assertEqual(result.age, 27)
        self.assertEqual(result.gender, "femme")
        self.assertEqual(result.work_school, "etudes")
        self.assertEqual(result.guarantor, "visale")
        self.assertEqual(result.move_in_date, "2026-09-01")
        self.assertEqual(result.rental_duration, "12 mois")

    def test_extract_renter_info_accepts_structured_extraction_callable(self) -> None:
        captured: dict[str, str] = {}

        def fake_structured_call(
            prompt: str, response_model: type[dict]
        ) -> dict[str, str]:
            _ = response_model
            captured["prompt"] = prompt
            return {
                "property_listing": "Appartement T2 Paris",
                "name": "Camille Durand",
                "age": "31",
                "gender": "madame",
                "work_school": "travail",
                "guarantor": "caution",
                "move_in_date": "2026-10-15",
                "rental_duration": "1 an",
            }

        result = extract_renter_info(
            "Message ignored when callable is provided",
            extraction_callable=fake_structured_call,
        )

        self.assertIn(
            "message_text: Message ignored when callable is provided",
            captured["prompt"],
        )
        self.assertEqual(result.name, "Camille Durand")
        self.assertEqual(result.age, 31)
        self.assertEqual(result.gender, "femme")
        self.assertEqual(result.work_school, "emploi")
        self.assertEqual(result.guarantor, "garant")

    def test_extract_renter_info_raises_validation_error_when_required_data_missing(
        self,
    ) -> None:
        text = (
            "Bonjour, je suis etudiante avec garant Visale, disponible des maintenant."
        )

        with self.assertRaises(ExtractionValidationError):
            extract_renter_info(text)

    def test_extract_renter_info_raises_parse_error_for_missing_keys(self) -> None:
        def malformed_callable(prompt: str) -> dict[str, str]:
            _ = prompt
            return {
                "name": "Renter",
                "age": "24",
            }

        with self.assertRaises(ExtractionParseError):
            extract_renter_info("Bonjour", extraction_callable=malformed_callable)


if __name__ == "__main__":
    unittest.main()
