from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.utils.compliance import (
    ComplianceAcknowledgementRequiredError,
    acknowledge_legal_disclaimer,
    check_legal_compliance_status,
    ensure_legal_acknowledgement,
    get_legal_disclaimer_text,
    has_legal_acknowledgement,
    load_legal_acknowledgement,
)


class LegalComplianceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_path = Path(self.temp_dir.name) / "legal-ack.json"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_first_run_requires_explicit_acknowledgement(self) -> None:
        with self.assertRaises(ComplianceAcknowledgementRequiredError) as context:
            ensure_legal_acknowledgement(ack_state_path=self.state_path)

        self.assertIn("Leboncoin Terms of Service", str(context.exception))
        self.assertIn("Acknowledgement required", str(context.exception))

    def test_acknowledgement_is_persisted_and_allows_usage(self) -> None:
        acknowledge_legal_disclaimer(
            ack_state_path=self.state_path,
            accepted=True,
            accepted_by="test-user",
            source="first_run",
        )

        state = ensure_legal_acknowledgement(ack_state_path=self.state_path)
        self.assertTrue(state.accepted)
        self.assertEqual(state.accepted_by, "test-user")
        self.assertTrue(has_legal_acknowledgement(ack_state_path=self.state_path))

    def test_version_mismatch_requires_reacknowledgement(self) -> None:
        acknowledge_legal_disclaimer(
            ack_state_path=self.state_path,
            accepted=True,
            version="old-version",
        )

        with self.assertRaises(ComplianceAcknowledgementRequiredError):
            ensure_legal_acknowledgement(
                ack_state_path=self.state_path,
                required_version="new-version",
                require_explicit_check=True,
            )

    def test_invalid_state_file_is_treated_as_unacknowledged(self) -> None:
        self.state_path.write_text("not-json", encoding="utf-8")

        state = load_legal_acknowledgement(ack_state_path=self.state_path)
        self.assertFalse(state.accepted)
        self.assertEqual(state.source, "invalid_state_file")

    def test_disclaimer_contains_manual_handoff_and_risk_language(self) -> None:
        text = get_legal_disclaimer_text()

        self.assertIn("anti-automation", text)
        self.assertIn("No bypass is allowed", text)
        self.assertIn("legal consequences", text)

    def test_acknowledgement_requires_explicit_acceptance_flag(self) -> None:
        with self.assertRaises(ValueError) as context:
            acknowledge_legal_disclaimer(ack_state_path=self.state_path)

        self.assertIn("accepted=True", str(context.exception))

    def test_check_status_reports_missing_state_reason(self) -> None:
        status = check_legal_compliance_status(ack_state_path=self.state_path)

        self.assertFalse(status.is_acknowledged)
        self.assertEqual(status.reason, "first_run")

    def test_compliance_helpers_are_importable_from_utils_package(self) -> None:
        from src.utils import (
            acknowledge_legal_disclaimer as exported_acknowledge,
            check_legal_compliance_status as exported_check,
        )

        self.assertIs(exported_acknowledge, acknowledge_legal_disclaimer)
        self.assertIs(exported_check, check_legal_compliance_status)


if __name__ == "__main__":
    unittest.main()
