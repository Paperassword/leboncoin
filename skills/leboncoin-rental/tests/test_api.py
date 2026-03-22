from __future__ import annotations

# pyright: reportMissingImports=false

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.auth import ApiAuthSettings
from src.api.main import create_app
from src.storage.database import DatabaseManager, init_database
from src.storage.search import SemanticSearchService
from src.storage.vector_store import VectorStore


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "api-test.db"
        init_database(database_path=self.database_path)
        self.api_token = "test-token"

        self.database_manager = DatabaseManager(database_path=self.database_path)
        self.semantic_service = SemanticSearchService(
            self.database_manager,
            embedding_function=self._fake_embedding,
        )
        self.vector_store = VectorStore(self.database_manager)

        app = create_app(
            database_manager=self.database_manager,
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
        if "garant" in normalized:
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]

    def _auth_headers(self, token: str | None = None) -> dict[str, str]:
        resolved_token = self.api_token if token is None else token
        return {"Authorization": f"Bearer {resolved_token}"}

    def test_rejects_unauthenticated_requests(self) -> None:
        response = self.client.get("/api/messages")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["message"], "Missing bearer token")

    def test_rejects_invalid_token(self) -> None:
        response = self.client.get(
            "/api/messages", headers=self._auth_headers("wrong-token")
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["message"], "Invalid API token")

    def test_messages_crud_flow(self) -> None:
        create_response = self.client.post(
            "/api/messages",
            json={
                "external_message_id": "api-001",
                "thread_id": "thread-api",
                "sender_name": "Alice",
                "raw_text": "Bonjour, je travaille en CDI.",
                "is_unread": True,
                "metadata": {"source": "api-test"},
            },
            headers=self._auth_headers(),
        )
        self.assertEqual(create_response.status_code, 201)
        created = create_response.json()
        message_id = created["id"]

        list_response = self.client.get("/api/messages", headers=self._auth_headers())
        self.assertEqual(list_response.status_code, 200)
        listed = list_response.json()
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], message_id)

        get_response = self.client.get(
            f"/api/messages/{message_id}", headers=self._auth_headers()
        )
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(get_response.json()["external_message_id"], "api-001")

        update_response = self.client.patch(
            f"/api/messages/{message_id}",
            json={"is_unread": False, "guarantor": "visale"},
            headers=self._auth_headers(),
        )
        self.assertEqual(update_response.status_code, 200)
        updated = update_response.json()
        self.assertFalse(updated["is_unread"])
        self.assertEqual(updated["guarantor"], "visale")

        delete_response = self.client.delete(
            f"/api/messages/{message_id}", headers=self._auth_headers()
        )
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json(), {"deleted": True})

        missing_response = self.client.get(
            f"/api/messages/{message_id}", headers=self._auth_headers()
        )
        self.assertEqual(missing_response.status_code, 404)
        self.assertEqual(missing_response.json()["code"], "http_404")

    def test_search_keyword_path(self) -> None:
        self.client.post(
            "/api/messages",
            json={
                "external_message_id": "api-100",
                "thread_id": "thread-search",
                "sender_name": "Camille",
                "raw_text": "Bonsoir, j'ai un garant visale.",
            },
            headers=self._auth_headers(),
        )
        self.client.post(
            "/api/messages",
            json={
                "external_message_id": "api-101",
                "thread_id": "thread-search",
                "sender_name": "Bruno",
                "raw_text": "Bonjour, je peux visiter demain.",
            },
            headers=self._auth_headers(),
        )

        search_response = self.client.get(
            "/api/search",
            params={"query": "garant", "mode": "keyword", "limit": 10},
            headers=self._auth_headers(),
        )

        self.assertEqual(search_response.status_code, 200)
        payload = search_response.json()
        self.assertEqual(payload["mode"], "keyword")
        self.assertGreaterEqual(payload["total"], 1)
        self.assertEqual(
            payload["results"][0]["message"]["external_message_id"], "api-100"
        )

    def test_search_semantic_path(self) -> None:
        first = self.client.post(
            "/api/messages",
            json={
                "external_message_id": "api-200",
                "thread_id": "thread-semantic",
                "sender_name": "Alice",
                "raw_text": "Bonjour, je travaille en CDI.",
            },
            headers=self._auth_headers(),
        ).json()
        second = self.client.post(
            "/api/messages",
            json={
                "external_message_id": "api-201",
                "thread_id": "thread-semantic",
                "sender_name": "Bruno",
                "raw_text": "Bonjour, j'ai un garant.",
            },
            headers=self._auth_headers(),
        ).json()

        self.vector_store.store_embedding(first["id"], [1.0, 0.0, 0.0])
        self.vector_store.store_embedding(second["id"], [0.0, 1.0, 0.0])

        search_response = self.client.get(
            "/api/search",
            params={"query": "profil cdi", "mode": "semantic", "limit": 5},
            headers=self._auth_headers(),
        )

        self.assertEqual(search_response.status_code, 200)
        payload = search_response.json()
        self.assertEqual(payload["mode"], "semantic")
        self.assertEqual(
            payload["results"][0]["message"]["external_message_id"], "api-200"
        )
        self.assertGreater(
            payload["results"][0]["score"], payload["results"][1]["score"]
        )

    def test_validation_error_shape(self) -> None:
        response = self.client.post(
            "/api/messages",
            json={"raw_text": ""},
            headers=self._auth_headers(),
        )

        self.assertEqual(response.status_code, 422)
        payload = response.json()
        self.assertEqual(payload["code"], "validation_error")
        self.assertIn("details", payload)


if __name__ == "__main__":
    unittest.main()
