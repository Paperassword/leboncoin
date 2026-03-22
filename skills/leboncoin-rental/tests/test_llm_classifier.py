from __future__ import annotations

# pyright: reportMissingImports=false

import unittest

from src.llm import classify_message_relevance, is_rental_related_message


class RentalMessageClassifierTests(unittest.TestCase):
    def test_classifies_clear_rental_inquiry_as_true(self) -> None:
        text = (
            "Bonjour, je suis interesse par votre appartement T2. "
            "Je peux envoyer mon dossier locataire avec garant Visale."
        )

        result = classify_message_relevance(text)

        self.assertTrue(result.is_rental_related)
        self.assertGreaterEqual(result.rental_signal_count, 3)
        self.assertIn("appartement", result.matched_rental_signals)

    def test_classifies_availability_and_move_in_message_as_true(self) -> None:
        text = (
            "Votre studio est-il toujours disponible ? "
            "Je peux emmenager a partir du 1er avril."
        )

        self.assertTrue(is_rental_related_message(text))

    def test_classifies_greeting_only_message_as_false(self) -> None:
        result = classify_message_relevance("Bonjour et merci")

        self.assertFalse(result.is_rental_related)
        self.assertEqual(result.rental_signal_count, 0)

    def test_classifies_common_shipping_marketplace_message_as_false(self) -> None:
        text = "Bonjour, envoi possible via Mondial Relay ? Paiement Paypal uniquement."

        result = classify_message_relevance(text)

        self.assertFalse(result.is_rental_related)
        self.assertGreaterEqual(result.non_rental_signal_count, 2)
        self.assertIn("mondial relay", result.matched_non_rental_signals)

    def test_classifies_generic_availability_message_as_false(self) -> None:
        self.assertFalse(
            is_rental_related_message("Bonjour, c'est toujours disponible ?")
        )

    def test_handles_empty_or_none_as_false(self) -> None:
        self.assertFalse(is_rental_related_message(""))
        self.assertFalse(is_rental_related_message(None))


if __name__ == "__main__":
    unittest.main()
