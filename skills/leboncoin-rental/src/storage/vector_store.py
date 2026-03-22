from __future__ import annotations

# pyright: reportMissingImports=false

import sqlite3
import struct
from dataclasses import dataclass
from math import isfinite
from typing import Any, Sequence

from .database import DatabaseManager
from .embeddings import DEFAULT_EMBEDDING_MODEL


@dataclass(frozen=True)
class VectorStoreCapabilities:
    sqlite_vec_available: bool
    sqlite_vec_error: str | None = None


@dataclass(frozen=True)
class StoredEmbedding:
    message_id: str
    model_name: str
    dimensions: int
    vector: list[float]
    embedding_blob: bytes
    created_at: str


def _import_sqlite_vec_module() -> Any:
    import sqlite_vec

    return sqlite_vec


class VectorStore:
    def __init__(self, database_manager: DatabaseManager | None = None) -> None:
        self._database_manager = database_manager or DatabaseManager()

    def ensure_indexes(self) -> None:
        with self._database_manager.connect() as connection:
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_message_embeddings_model_created "
                "ON message_embeddings(model_name, created_at DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_message_embeddings_created "
                "ON message_embeddings(created_at DESC)"
            )

    def get_capabilities(self) -> VectorStoreCapabilities:
        with self._database_manager.connect() as connection:
            enabled, error = self._try_enable_sqlite_vec(connection)
        return VectorStoreCapabilities(
            sqlite_vec_available=enabled,
            sqlite_vec_error=error,
        )

    def store_embedding(
        self,
        message_id: str,
        vector: Sequence[float],
        *,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
    ) -> StoredEmbedding:
        normalized_vector = self._normalize_vector(vector)
        embedding_blob = self._pack_vector(normalized_vector)
        dimensions = len(normalized_vector)

        self.ensure_indexes()

        with self._database_manager.connect() as connection:
            connection.execute(
                """
                INSERT INTO message_embeddings(
                    message_id,
                    model_name,
                    dimensions,
                    embedding_blob
                ) VALUES(
                    :message_id,
                    :model_name,
                    :dimensions,
                    :embedding_blob
                )
                ON CONFLICT(message_id) DO UPDATE SET
                    model_name = excluded.model_name,
                    dimensions = excluded.dimensions,
                    embedding_blob = excluded.embedding_blob,
                    created_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                {
                    "message_id": message_id,
                    "model_name": model_name,
                    "dimensions": dimensions,
                    "embedding_blob": embedding_blob,
                },
            )
            connection.execute(
                "UPDATE messages SET embedding = :embedding_blob WHERE id = :message_id",
                {"message_id": message_id, "embedding_blob": embedding_blob},
            )

        stored = self.get_embedding(message_id)
        if stored is None:
            raise RuntimeError("Stored embedding could not be read back")
        return stored

    def get_embedding(self, message_id: str) -> StoredEmbedding | None:
        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                """
                SELECT
                    message_id,
                    model_name,
                    dimensions,
                    embedding_blob,
                    created_at
                FROM message_embeddings
                WHERE message_id = :message_id
                """,
                {"message_id": message_id},
            ).fetchone()

        if row is None:
            return None

        dimensions = int(row["dimensions"])
        embedding_blob = bytes(row["embedding_blob"])
        vector = self._unpack_vector(embedding_blob, dimensions)
        return StoredEmbedding(
            message_id=row["message_id"],
            model_name=row["model_name"],
            dimensions=dimensions,
            vector=vector,
            embedding_blob=embedding_blob,
            created_at=row["created_at"],
        )

    def _normalize_vector(self, vector: Sequence[float]) -> list[float]:
        if not vector:
            raise ValueError("vector must be a non-empty sequence")

        normalized: list[float] = []
        for value in vector:
            coerced = float(value)
            if not isfinite(coerced):
                raise ValueError("vector contains non-finite value")
            normalized.append(coerced)
        return normalized

    def _pack_vector(self, vector: Sequence[float]) -> bytes:
        return struct.pack(f"<{len(vector)}f", *vector)

    def _unpack_vector(self, payload: bytes, dimensions: int) -> list[float]:
        if dimensions <= 0:
            raise ValueError("dimensions must be positive")
        expected_size = dimensions * 4
        if len(payload) != expected_size:
            raise ValueError(
                "embedding blob size mismatch: "
                f"expected {expected_size} bytes for {dimensions} dimensions, "
                f"got {len(payload)}"
            )
        unpacked = struct.unpack(f"<{dimensions}f", payload)
        return [float(value) for value in unpacked]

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
