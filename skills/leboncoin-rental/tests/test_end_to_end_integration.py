from __future__ import annotations

# pyright: reportMissingImports=false

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.auth import ApiAuthSettings
from src.api.main import create_app
from src.models import PropertyListing
from src.services.reply_service import generate_reply
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository, PropertyListingRepository
from src.storage.search import SemanticSearchService
from src.storage.vector_store import VectorStore


class EndToEndIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "e2e-integration.db"
        init_database(database_path=self.database_path)

        self.database_manager = DatabaseManager(database_path=self.database_path)
        self.message_repository = MessageRepository(self.database_manager)
        self.property_repository = PropertyListingRepository(self.database_manager)
        self.vector_store = VectorStore(self.database_manager)
        self.semantic_service = SemanticSearchService(
            self.database_manager,
            embedding_function=self._fake_embedding,
        )
        self.api_token = "e2e-token"

        app = create_app(
            database_manager=self.database_manager,
            message_repository=self.message_repository,
            semantic_search_service=self.semantic_service,
            auth_settings=ApiAuthSettings(enabled=True, token=self.api_token),
        )
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _fake_embedding(self, text: str, **_kwargs: object) -> list[float]:
        normalized = text.lower()
        if "cdi" in normalized:
            return [1.0, 0.0, 0.0]
        if "etudiant" in normalized:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_token}"}

    def test_happy_path_storage_search_reply_generation(self) -> None:
        listing = self.property_repository.create(
            PropertyListing(
                external_listing_id="listing-e2e-001",
                title="Studio Wazemmes",
                city="Lille",
                rent_amount=650.0,
                charges_amount=40.0,
                area_sqm=27.0,
                status="active",
            )
        )

        previous_message = self.client.post(
            "/api/messages",
            json={
                "external_message_id": "e2e-001",
                "thread_id": "thread-e2e-1",
                "sender_name": "Lea",
                "raw_text": "Bonjour, j'ai un dossier complet et un garant.",
                "is_unread": True,
            },
            headers=self._auth_headers(),
        )
        self.assertEqual(previous_message.status_code, 201)
        previous_payload = previous_message.json()

        target_message = self.client.post(
            "/api/messages",
            json={
                "external_message_id": "e2e-002",
                "thread_id": "thread-e2e-1",
                "sender_name": "Lea",
                "work_school": "CDI",
                "guarantor": "visale",
                "move_in_date": "2026-10-01",
                "rental_duration": "12 mois",
                "raw_text": "Bonjour, je suis en CDI et disponible pour une visite.",
                "is_unread": True,
            },
            headers=self._auth_headers(),
        )
        self.assertEqual(target_message.status_code, 201)
        target_payload = target_message.json()

        self.property_repository.attach_to_message(previous_payload["id"], listing.id)
        self.property_repository.attach_to_message(target_payload["id"], listing.id)

        self.vector_store.store_embedding(previous_payload["id"], [0.2, 0.8, 0.0])
        self.vector_store.store_embedding(target_payload["id"], [1.0, 0.0, 0.0])

        search_response = self.client.get(
            "/api/search",
            params={"query": "profil cdi", "mode": "semantic", "limit": 2},
            headers=self._auth_headers(),
        )
        self.assertEqual(search_response.status_code, 200)
        search_payload = search_response.json()
        self.assertEqual(
            search_payload["results"][0]["message"]["id"], target_payload["id"]
        )

        draft = generate_reply(
            search_payload["results"][0]["message"]["id"],
            message_repository=self.message_repository,
            database_manager=self.database_manager,
        )

        self.assertIn("Merci pour votre message concernant", draft.reply_text)
        self.assertIn("Studio Wazemmes", draft.context["property_listing"])
        self.assertIn("loyer: 650 EUR", draft.context["property_details"])
        self.assertIn("Contexte recent:", draft.context["conversation_context"])
        self.assertIn("dossier complet", draft.context["conversation_context"].lower())

    def test_failure_path_invalid_generation_output_falls_back_to_template(
        self,
    ) -> None:
        created = self.client.post(
            "/api/messages",
            json={
                "external_message_id": "e2e-fail-001",
                "thread_id": "thread-e2e-fail",
                "sender_name": "Nina",
                "raw_text": "Bonjour, je suis interessee par votre annonce.",
            },
            headers=self._auth_headers(),
        )
        self.assertEqual(created.status_code, 201)
        created_payload = created.json()

        self.vector_store.store_embedding(created_payload["id"], [1.0, 0.0, 0.0])

        search_response = self.client.get(
            "/api/search",
            params={"query": "cdi", "mode": "semantic", "limit": 1},
            headers=self._auth_headers(),
        )
        self.assertEqual(search_response.status_code, 200)
        result_id = search_response.json()["results"][0]["message"]["id"]

        def invalid_generation(*_args: object, **_kwargs: object) -> dict[str, str]:
            return {"reply": "```markdown\n- voici une reponse\n```"}

        draft = generate_reply(
            result_id,
            message_repository=self.message_repository,
            database_manager=self.database_manager,
            generation_callable=invalid_generation,
        )

        self.assertNotIn("```", draft.reply_text)
        self.assertIn("Merci pour votre message", draft.reply_text)
        self.assertGreaterEqual(len(draft.candidate_replies), 1)


if __name__ == "__main__":
    unittest.main()
