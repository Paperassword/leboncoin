from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.storage.database import DatabaseManager, init_database
from src.services.template_service import (
    create_reply_template,
    delete_reply_template,
    list_reply_templates,
    render_template_content,
    resolve_active_reply_template,
    seed_starter_reply_templates,
    update_reply_template,
)


class ReplyTemplateServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "templates.db"
        init_database(database_path=self.database_path)
        self.database_manager = DatabaseManager(database_path=self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_seed_starter_templates_creates_common_french_templates(self) -> None:
        templates = seed_starter_reply_templates(database_manager=self.database_manager)

        self.assertGreaterEqual(len(templates), 5)
        template_keys = {item.template_key for item in templates}
        self.assertIn("standard_reply_v1", template_keys)
        self.assertIn("visit_proposal_v1", template_keys)
        self.assertIn("documents_request_v1", template_keys)

        standard = resolve_active_reply_template(
            template_key="standard_reply_v1",
            language="fr",
            database_manager=self.database_manager,
        )
        self.assertIsNotNone(standard)
        assert standard is not None
        placeholders = standard.variables.get("placeholders", [])
        self.assertIn("name", placeholders)
        self.assertIn("property", placeholders)
        self.assertIn("date", placeholders)

    def test_template_crud_and_variable_rendering(self) -> None:
        created = create_reply_template(
            template_key="custom_follow_up_v1",
            title="Relance",
            language="fr",
            category="suivi",
            tone="professionnel",
            content="Bonjour {name}, votre dossier pour {property} est attendu avant {date}.",
            variables={"required": ["name", "property", "date"]},
            database_manager=self.database_manager,
        )
        self.assertTrue(created.is_active)

        listed = list_reply_templates(database_manager=self.database_manager)
        self.assertIn("custom_follow_up_v1", {item.template_key for item in listed})

        updated = update_reply_template(
            template_key="custom_follow_up_v1",
            content="Bonjour {name}, merci de confirmer votre interet pour {property} avant {date}.",
            is_active=False,
            database_manager=self.database_manager,
        )
        self.assertFalse(updated.is_active)

        rendered = render_template_content(
            updated.content,
            {"name": "Emma", "property": "T2 Lille", "date": "2026-06-02"},
        )
        self.assertIn("Emma", rendered)
        self.assertIn("T2 Lille", rendered)
        self.assertIn("2026-06-02", rendered)
        self.assertNotIn("{", rendered)

        deleted = delete_reply_template(
            template_key="custom_follow_up_v1",
            database_manager=self.database_manager,
        )
        self.assertTrue(deleted)

    def test_resolve_active_template_ignores_inactive_entries(self) -> None:
        create_reply_template(
            template_key="inactive_check_v1",
            title="Inactive",
            language="fr",
            content="Bonjour {name}",
            variables={"required": ["name"]},
            is_active=False,
            database_manager=self.database_manager,
        )

        resolved = resolve_active_reply_template(
            template_key="inactive_check_v1",
            language="fr",
            database_manager=self.database_manager,
            auto_seed=False,
        )
        self.assertIsNone(resolved)


if __name__ == "__main__":
    unittest.main()
