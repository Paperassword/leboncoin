from __future__ import annotations

# pyright: reportMissingImports=false

import json
import math
import sqlite3
import struct
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .database import DatabaseManager
from .embeddings import DEFAULT_EMBEDDING_MODEL, generate_embedding
from .repositories import MessageRecord, MessageRepository


_SUPPORTED_MESSAGE_FILTERS = {
    "platform",
    "external_message_id",
    "thread_id",
    "user_id",
    "property_listing_id",
    "rental_id",
    "sender_name",
    "age",
    "gender",
    "work_school",
    "guarantor",
    "move_in_date",
    "rental_duration",
    "language",
    "is_unread",
}


@dataclass(frozen=True)
class SemanticSearchResult:
    message: MessageRecord
    similarity: float
    model_name: str
    dimensions: int


class SemanticSearchService:
    def __init__(
        self,
        database_manager: DatabaseManager | None = None,
        *,
        embedding_function: Callable[..., list[float]] = generate_embedding,
    ) -> None:
        self._database_manager = database_manager or DatabaseManager()
        self._message_repository = MessageRepository(self._database_manager)
        self._embedding_function = embedding_function

    def semantic_search(
        self,
        query: str,
        limit: int = 10,
        *,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
        filters: Mapping[str, Any] | None = None,
        candidate_pool_size: int | None = None,
    ) -> list[SemanticSearchResult]:
        normalized_query = (query or "").strip()
        if not normalized_query:
            raise ValueError("query must not be empty")

        if limit <= 0:
            return []

        if candidate_pool_size is not None and candidate_pool_size <= 0:
            raise ValueError("candidate_pool_size must be a positive integer")

        query_vector = self._embedding_function(normalized_query, model_name=model_name)
        dimensions = len(query_vector)
        if dimensions == 0:
            return []

        candidate_limit = candidate_pool_size or max(limit * 10, 50)
        sql_filter_clauses, sql_filter_params, metadata_filters = self._build_filters(
            filters
        )
        where_filters = ""
        if sql_filter_clauses:
            where_filters = " AND " + " AND ".join(sql_filter_clauses)

        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT
                    me.message_id,
                    me.model_name,
                    me.dimensions,
                    me.embedding_blob,
                    m.metadata_json,
                    me.created_at
                FROM message_embeddings AS me
                JOIN messages AS m ON m.id = me.message_id
                WHERE me.model_name = :model_name
                  AND me.dimensions = :dimensions
                """
                + where_filters
                + " ORDER BY me.created_at DESC LIMIT :candidate_limit",
                {
                    "model_name": model_name,
                    "dimensions": dimensions,
                    "candidate_limit": candidate_limit,
                    **sql_filter_params,
                },
            ).fetchall()

        scored: list[tuple[str, float, str, int]] = []
        for row in rows:
            metadata = self._parse_metadata_json(row["metadata_json"])
            if not self._matches_metadata_filters(metadata, metadata_filters):
                continue

            try:
                candidate_vector = self._unpack_vector(
                    bytes(row["embedding_blob"]),
                    int(row["dimensions"]),
                )
            except ValueError:
                continue

            similarity = self._cosine_similarity(query_vector, candidate_vector)
            if similarity is None:
                continue

            scored.append(
                (
                    row["message_id"],
                    similarity,
                    row["model_name"],
                    int(row["dimensions"]),
                )
            )

        scored.sort(key=lambda item: item[1], reverse=True)

        results: list[SemanticSearchResult] = []
        for message_id, similarity, result_model_name, result_dimensions in scored[
            :limit
        ]:
            message = self._message_repository.get_by_id(message_id)
            if message is None:
                continue
            results.append(
                SemanticSearchResult(
                    message=message,
                    similarity=similarity,
                    model_name=result_model_name,
                    dimensions=result_dimensions,
                )
            )

        return results

    def _build_filters(
        self, filters: Mapping[str, Any] | None
    ) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
        if not filters:
            return [], {}, {}

        clauses: list[str] = []
        params: dict[str, Any] = {}
        metadata_filters: dict[str, Any] = {}

        for key, value in filters.items():
            if key == "metadata":
                if not isinstance(value, Mapping):
                    raise ValueError("filters['metadata'] must be a mapping")
                metadata_filters.update(dict(value))
                continue

            if key.startswith("metadata."):
                metadata_filters[key.split(".", 1)[1]] = value
                continue

            if key not in _SUPPORTED_MESSAGE_FILTERS:
                raise ValueError(f"Unsupported semantic search filter: {key}")

            param_name = f"filter_{key}"
            if value is None:
                clauses.append(f"m.{key} IS NULL")
                continue

            if key == "is_unread":
                params[param_name] = int(bool(value))
            else:
                params[param_name] = value
            clauses.append(f"m.{key} = :{param_name}")

        return clauses, params, metadata_filters

    def _parse_metadata_json(self, metadata_json: str | None) -> dict[str, Any]:
        if not metadata_json:
            return {}

        try:
            parsed = json.loads(metadata_json)
        except json.JSONDecodeError:
            return {}

        if isinstance(parsed, dict):
            return parsed
        return {}

    def _matches_metadata_filters(
        self, metadata: Mapping[str, Any], metadata_filters: Mapping[str, Any]
    ) -> bool:
        for key, expected in metadata_filters.items():
            if metadata.get(key) != expected:
                return False
        return True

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

    def _cosine_similarity(self, lhs: list[float], rhs: list[float]) -> float | None:
        if not lhs or not rhs or len(lhs) != len(rhs):
            return None

        numerator = sum(left * right for left, right in zip(lhs, rhs))
        lhs_norm = math.sqrt(sum(value * value for value in lhs))
        rhs_norm = math.sqrt(sum(value * value for value in rhs))
        if lhs_norm == 0.0 or rhs_norm == 0.0:
            return None

        return numerator / (lhs_norm * rhs_norm)


def semantic_search(
    query: str,
    limit: int = 10,
    *,
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    filters: Mapping[str, Any] | None = None,
    candidate_pool_size: int | None = None,
    database_manager: DatabaseManager | None = None,
) -> list[SemanticSearchResult]:
    service = SemanticSearchService(database_manager)
    return service.semantic_search(
        query,
        limit,
        model_name=model_name,
        filters=filters,
        candidate_pool_size=candidate_pool_size,
    )
