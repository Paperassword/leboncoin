from __future__ import annotations

import tempfile
import unittest
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from src.models import Message, PropertyListing
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository, PropertyListingRepository

_SERVICE_PATH = (
    Path(__file__).resolve().parents[1] / "src" / "services" / "reply_service.py"
)
_SERVICE_SPEC = spec_from_file_location("reply_service", _SERVICE_PATH)
if _SERVICE_SPEC is None or _SERVICE_SPEC.loader is None:
    raise RuntimeError("Unable to load reply service module for tests")
_SERVICE_MODULE = module_from_spec(_SERVICE_SPEC)
sys.modules[_SERVICE_SPEC.name] = _SERVICE_MODULE
_SERVICE_SPEC.loader.exec_module(_SERVICE_MODULE)

generate_reply = _SERVICE_MODULE.generate_reply
cancel_reply = _SERVICE_MODULE.cancel_reply
confirm_reply = _SERVICE_MODULE.confirm_reply
is_reply_ready_for_send = _SERVICE_MODULE.is_reply_ready_for_send
replace_reply = _SERVICE_MODULE.replace_reply
start_reply_confirmation = _SERVICE_MODULE.start_reply_confirmation
ReplyDraft = _SERVICE_MODULE.ReplyDraft


class ReplyServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "messages.db"
        init_database(database_path=self.database_path)
        self.database_manager = DatabaseManager(database_path=self.database_path)
        self.repository = MessageRepository(self.database_manager)
        self.property_repository = PropertyListingRepository(self.database_manager)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_generate_reply_uses_active_template_and_populated_context(self) -> None:
        created = self.repository.create(
            message=Message(
                external_message_id="msg-reply-1",
                thread_id="thread-1",
                sender_name="Alice Martin",
                age=27,
                work_school="etudiante",
                guarantor="visale",
                move_in_date="2026-09-01",
                rental_duration="12 mois",
                raw_text="Bonjour, je suis interessee par votre annonce.",
                language="fr",
                metadata={"property_listing": "Studio Lille centre"},
            )
        )
        with self.database_manager.connect() as connection:
            connection.execute(
                "INSERT INTO reply_templates (id, template_key, title, language, category, tone, content, is_active) "
                "VALUES (:id, :template_key, :title, :language, :category, :tone, :content, :is_active)",
                {
                    "id": "tpl-1",
                    "template_key": "standard_reply_v1",
                    "title": "Reponse standard",
                    "language": "fr",
                    "category": "standard",
                    "tone": "professionnel",
                    "content": "{opening_line}\nMerci pour votre message concernant {property_listing}.\n{move_in_line}\n{signature}",
                    "is_active": 1,
                },
            )

        draft = generate_reply(
            created.id,
            message_repository=self.repository,
            database_manager=self.database_manager,
        )

        self.assertEqual(draft.template_source, "database")
        self.assertIn("Bonjour Alice Martin", draft.reply_text)
        self.assertIn("Studio Lille centre", draft.reply_text)
        self.assertIn("entrée dans les lieux", draft.reply_text)
        self.assertIn("Cordialement", draft.reply_text)
        self.assertNotIn("{", draft.reply_text)

    def test_generate_reply_handles_sparse_context_with_built_in_template(self) -> None:
        created = self.repository.create(
            message=Message(
                external_message_id="msg-reply-2",
                thread_id="thread-2",
                sender_name=None,
                raw_text="Bonjour",
                language="fr",
            )
        )

        draft = generate_reply(
            created.id,
            message_repository=self.repository,
            database_manager=self.database_manager,
        )

        self.assertEqual(draft.template_source, "database")
        self.assertTrue(draft.reply_text.startswith("Bonjour"))
        self.assertIn("Merci pour votre message", draft.reply_text)
        self.assertIn("le logement", draft.reply_text)
        self.assertIn("Seriez-vous disponible pour un echange rapide", draft.reply_text)
        self.assertNotIn("{", draft.reply_text)

    def test_confirmation_flow_confirm_from_pending(self) -> None:
        draft = ReplyDraft(
            message_id="msg-1",
            thread_id="thread-1",
            template_key="standard_reply_v1",
            template_source="built_in",
            language="fr",
            prompt="prompt",
            reply_text="Bonjour, merci pour votre message.",
            context={"opening_line": "Bonjour,"},
        )

        confirmation = start_reply_confirmation(draft)
        self.assertEqual(confirmation.state, "pending")
        self.assertFalse(is_reply_ready_for_send(confirmation))

        confirmed = confirm_reply(confirmation)
        self.assertEqual(confirmed.state, "confirmed")
        self.assertTrue(is_reply_ready_for_send(confirmed))

    def test_generate_reply_exposes_multiple_candidate_replies(self) -> None:
        created = self.repository.create(
            message=Message(
                external_message_id="msg-reply-3",
                thread_id="thread-3",
                sender_name="Claire",
                raw_text="Bonjour, votre annonce m'interesse.",
                language="fr",
                metadata={"property_listing": "T2 Nantes"},
            )
        )

        def candidate_generator(*args, **kwargs):
            return {
                "candidates": [
                    "Bonjour Claire, merci pour votre message concernant T2 Nantes. Cordialement,",
                    "Bonjour Claire, merci pour votre interet. Je suis disponible pour organiser une visite. Cordialement,",
                ]
            }

        draft = generate_reply(
            created.id,
            message_repository=self.repository,
            database_manager=self.database_manager,
            generation_callable=candidate_generator,
        )

        self.assertEqual(len(draft.candidate_replies), 2)
        self.assertEqual(draft.reply_text, draft.candidate_replies[0])
        self.assertIn("Cordialement", draft.candidate_replies[1])

    def test_generate_reply_builds_property_and_conversation_context(self) -> None:
        listing = self.property_repository.create(
            PropertyListing(
                external_listing_id="listing-ctx-1",
                title="T2 Republique",
                city="Lille",
                rent_amount=780.0,
                charges_amount=50.0,
                area_sqm=33.0,
                status="active",
            )
        )

        previous = self.repository.create(
            message=Message(
                external_message_id="msg-reply-ctx-prev",
                thread_id="thread-ctx-1",
                sender_name="Camille",
                raw_text="Bonjour, je confirme mon interet pour l'appartement et je peux envoyer les justificatifs.",
                language="fr",
            )
        )
        self.property_repository.attach_to_message(previous.id, listing.id)

        current = self.repository.create(
            message=Message(
                external_message_id="msg-reply-ctx-cur",
                thread_id="thread-ctx-1",
                sender_name="Camille",
                raw_text="Je suis disponible pour visiter jeudi en fin d'apres-midi.",
                language="fr",
            )
        )
        self.property_repository.attach_to_message(current.id, listing.id)

        draft = generate_reply(
            current.id,
            message_repository=self.repository,
            database_manager=self.database_manager,
        )

        self.assertIn("T2 Republique", draft.context["property_listing"])
        self.assertIn("Lille", draft.context["property_listing"])
        self.assertIn("loyer: 780 EUR", draft.context["property_details"])
        self.assertIn("surface: 33 m2", draft.context["property_details"])
        self.assertIn("Contexte recent:", draft.context["conversation_context"])
        self.assertIn(
            "je confirme mon interet",
            draft.context["conversation_context"].lower(),
        )
        self.assertLessEqual(len(draft.context["conversation_context"]), 360)

    def test_generate_reply_without_property_or_thread_keeps_context_light(
        self,
    ) -> None:
        created = self.repository.create(
            message=Message(
                external_message_id="msg-reply-ctx-light",
                sender_name="",
                raw_text="Bonjour",
                language="fr",
            )
        )

        draft = generate_reply(
            created.id,
            message_repository=self.repository,
            database_manager=self.database_manager,
        )

        self.assertEqual(draft.context["property_listing"], "le logement")
        self.assertEqual(draft.context["property_details"], "")
        self.assertEqual(draft.context["conversation_context"], "")
        self.assertTrue(draft.reply_text.startswith("Bonjour"))

    def test_generate_reply_deduplicates_repeated_sentences_in_candidates(self) -> None:
        created = self.repository.create(
            message=Message(
                external_message_id="msg-reply-dedupe",
                thread_id="thread-dedupe-1",
                sender_name="Sami",
                raw_text="Bonjour, votre annonce m'interesse.",
                language="fr",
            )
        )

        def repeated_candidate_generator(*args, **kwargs):
            return {
                "candidates": [
                    "Bonjour Sami. Merci pour votre message. Merci pour votre message. Cordialement.",
                    "Bonjour Sami. Merci pour votre message. Cordialement.",
                ]
            }

        draft = generate_reply(
            created.id,
            message_repository=self.repository,
            database_manager=self.database_manager,
            generation_callable=repeated_candidate_generator,
        )

        self.assertEqual(len(draft.candidate_replies), 1)
        self.assertEqual(
            draft.reply_text,
            "Bonjour Sami. Merci pour votre message. Cordialement.",
        )

    def test_confirmation_flow_cancel_prevents_further_transitions(self) -> None:
        draft = ReplyDraft(
            message_id="msg-2",
            thread_id="thread-2",
            template_key="standard_reply_v1",
            template_source="built_in",
            language="fr",
            prompt="prompt",
            reply_text="Bonjour, je vous remercie.",
            context={"opening_line": "Bonjour,"},
        )

        confirmation = start_reply_confirmation(draft)
        cancelled = cancel_reply(confirmation)

        self.assertEqual(cancelled.state, "cancelled")
        self.assertFalse(is_reply_ready_for_send(cancelled))

        with self.assertRaises(ValueError):
            confirm_reply(cancelled)

        with self.assertRaises(ValueError):
            replace_reply(cancelled, replacement_text="Texte remplace")

    def test_confirmation_flow_replace_then_confirm(self) -> None:
        draft = ReplyDraft(
            message_id="msg-3",
            thread_id=None,
            template_key="standard_reply_v1",
            template_source="built_in",
            language="fr",
            prompt="prompt",
            reply_text="Bonjour, message initial.",
            context={"opening_line": "Bonjour,"},
        )

        confirmation = start_reply_confirmation(draft)
        edited = replace_reply(
            confirmation,
            replacement_text=" Bonjour, message modifie et valide. ",
        )

        self.assertEqual(edited.state, "edited")
        self.assertEqual(edited.final_reply_text, "Bonjour, message modifie et valide.")
        self.assertEqual(edited.draft_text, "Bonjour, message initial.")
        self.assertFalse(is_reply_ready_for_send(edited))

        confirmed = confirm_reply(edited)
        self.assertEqual(confirmed.state, "confirmed")
        self.assertEqual(
            confirmed.final_reply_text,
            "Bonjour, message modifie et valide.",
        )

    def test_confirmation_flow_rejects_empty_replacement(self) -> None:
        draft = ReplyDraft(
            message_id="msg-4",
            thread_id=None,
            template_key="standard_reply_v1",
            template_source="built_in",
            language="fr",
            prompt="prompt",
            reply_text="Bonjour.",
            context={"opening_line": "Bonjour,"},
        )

        confirmation = start_reply_confirmation(draft)
        with self.assertRaises(ValueError):
            replace_reply(confirmation, replacement_text="   ")


if __name__ == "__main__":
    unittest.main()
