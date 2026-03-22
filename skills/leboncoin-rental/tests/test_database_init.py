from __future__ import annotations

# pyright: reportMissingImports=false

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.storage.database import init_database


class DatabaseInitTests(unittest.TestCase):
    def test_init_database_uses_configured_path_and_creates_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            database_path = Path(tmp_dir) / "runtime.db"
            settings_path = Path(tmp_dir) / "settings.yaml"
            settings_path.write_text(
                f'database_path: "{database_path}"\n',
                encoding="utf-8",
            )

            result = init_database(settings_path=settings_path)

            self.assertEqual(result.database_path, database_path)
            self.assertTrue(database_path.exists())
            with sqlite3.connect(database_path) as connection:
                table_names = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view');"
                    ).fetchall()
                }
            self.assertIn("users", table_names)
            self.assertIn("messages", table_names)
            self.assertIn("messages_fts", table_names)

    def test_init_database_does_not_fail_when_sqlite_vec_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            database_path = Path(tmp_dir) / "runtime.db"
            with patch(
                "src.storage.database._import_sqlite_vec_module",
                side_effect=ImportError("sqlite_vec not installed"),
            ):
                result = init_database(database_path=database_path)

            self.assertFalse(result.sqlite_vec_enabled)
            self.assertIsNotNone(result.sqlite_vec_error)
            assert result.sqlite_vec_error is not None
            self.assertIn("import failed", result.sqlite_vec_error)
            with sqlite3.connect(database_path) as connection:
                row = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='users';"
                ).fetchone()
            self.assertEqual(row, ("users",))


if __name__ == "__main__":
    unittest.main()
