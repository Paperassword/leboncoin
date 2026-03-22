from __future__ import annotations

# pyright: reportMissingImports=false

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_DATABASE_PATH = "./data/leboncoin-rental.db"


@dataclass(frozen=True)
class DatabaseInitResult:
    database_path: Path
    schema_path: Path
    sqlite_vec_enabled: bool
    sqlite_vec_error: str | None = None


def _import_sqlite_vec_module() -> Any:
    import sqlite_vec

    return sqlite_vec


class DatabaseManager:
    def __init__(
        self,
        *,
        settings_path: str | Path | None = None,
        database_path: str | Path | None = None,
        schema_path: str | Path | None = None,
    ) -> None:
        self.skill_root = Path(__file__).resolve().parents[2]
        self.settings_path = Path(
            settings_path or self.skill_root / "config" / "settings.yaml"
        )
        self.schema_path = self._resolve_path(
            schema_path or self.skill_root / "config" / "schema.sql"
        )

        settings = self._load_settings(self.settings_path)
        configured_database_path = database_path or settings.get(
            "database_path", DEFAULT_DATABASE_PATH
        )
        self.database_path = self._resolve_path(configured_database_path)

    def connect(self) -> sqlite3.Connection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.execute("PRAGMA foreign_keys = ON;")
        return connection

    def init_database(self) -> DatabaseInitResult:
        if not self.schema_path.exists():
            raise FileNotFoundError(f"Schema file not found: {self.schema_path}")

        schema_sql = self.schema_path.read_text(encoding="utf-8")
        sqlite_vec_enabled = False
        sqlite_vec_error: str | None = None

        with self.connect() as connection:
            sqlite_vec_enabled, sqlite_vec_error = self._try_enable_sqlite_vec(
                connection
            )
            connection.executescript(schema_sql)

        return DatabaseInitResult(
            database_path=self.database_path,
            schema_path=self.schema_path,
            sqlite_vec_enabled=sqlite_vec_enabled,
            sqlite_vec_error=sqlite_vec_error,
        )

    def _try_enable_sqlite_vec(
        self, connection: sqlite3.Connection
    ) -> tuple[bool, str | None]:
        try:
            sqlite_vec = _import_sqlite_vec_module()
        except Exception as exc:
            return False, f"sqlite-vec import failed: {exc}"

        try:
            connection.enable_load_extension(True)
        except Exception:
            pass

        try:
            load_callable = getattr(sqlite_vec, "load", None)
            if callable(load_callable):
                load_callable(connection)
                return True, None

            loadable_path = getattr(sqlite_vec, "loadable_path", None)
            if callable(loadable_path):
                extension_path = loadable_path()
                connection.load_extension(str(extension_path))
                return True, None

            return False, "sqlite-vec module has no supported load method"
        except Exception as exc:
            return False, f"sqlite-vec load failed: {exc}"
        finally:
            try:
                connection.enable_load_extension(False)
            except Exception:
                pass

    def _resolve_path(self, value: str | Path) -> Path:
        resolved = Path(value)
        if not resolved.is_absolute():
            resolved = (self.skill_root / resolved).resolve()
        return resolved

    def _load_settings(self, settings_path: Path) -> dict[str, str]:
        if not settings_path.exists():
            return {}

        lines = settings_path.read_text(encoding="utf-8").splitlines()
        parsed: dict[str, str] = {}
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            if raw_line.startswith(" ") or raw_line.startswith("\t"):
                continue
            key, value = line.split(":", 1)
            key = key.strip()
            if not key:
                continue
            parsed[key] = value.strip().strip('"').strip("'")
        return parsed


def init_database(
    *,
    settings_path: str | Path | None = None,
    database_path: str | Path | None = None,
    schema_path: str | Path | None = None,
) -> DatabaseInitResult:
    manager = DatabaseManager(
        settings_path=settings_path,
        database_path=database_path,
        schema_path=schema_path,
    )
    return manager.init_database()
