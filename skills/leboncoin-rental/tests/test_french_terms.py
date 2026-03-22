from __future__ import annotations

import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_TERMS_PATH = Path(__file__).resolve().parents[1] / "src" / "llm" / "french_terms.py"
_TERMS_SPEC = spec_from_file_location("french_terms", _TERMS_PATH)
if _TERMS_SPEC is None or _TERMS_SPEC.loader is None:
    raise RuntimeError("Unable to load french terms module for tests")
_TERMS_MODULE = module_from_spec(_TERMS_SPEC)
_TERMS_SPEC.loader.exec_module(_TERMS_MODULE)

is_known_rental_term = _TERMS_MODULE.is_known_rental_term
normalize_french_text = _TERMS_MODULE.normalize_french_text
normalize_rental_term = _TERMS_MODULE.normalize_rental_term


class FrenchTermsTests(unittest.TestCase):
    def test_normalize_french_text_is_case_and_accent_tolerant(self) -> None:
        self.assertEqual(normalize_french_text("  ÉtUDiAntE  "), "etudiante")
        self.assertEqual(normalize_french_text("À   PARTIR   DE"), "a partir de")

    def test_normalize_rental_term_maps_guarantor_synonyms(self) -> None:
        self.assertEqual(normalize_rental_term("CAUTION", field="guarantor"), "garant")
        self.assertEqual(
            normalize_rental_term("garantie visale", field="guarantor"), "visale"
        )

    def test_normalize_rental_term_maps_work_school_synonyms(self) -> None:
        self.assertEqual(
            normalize_rental_term("travail", field="work_school"), "emploi"
        )
        self.assertEqual(normalize_rental_term("école", field="work_school"), "etudes")

    def test_normalize_rental_term_uses_global_lookup_when_field_is_omitted(
        self,
    ) -> None:
        self.assertEqual(normalize_rental_term("GArAnt"), "garant")
        self.assertEqual(normalize_rental_term("Études"), "etudes")

    def test_normalize_rental_term_does_not_over_normalize_unknown_values(self) -> None:
        self.assertEqual(
            normalize_rental_term("Besoin d'un parking", field="property_listing"),
            "Besoin d'un parking",
        )
        self.assertFalse(is_known_rental_term("loyer", field="work_school"))


if __name__ == "__main__":
    unittest.main()
