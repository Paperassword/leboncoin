from __future__ import annotations

# pyright: reportMissingImports=false

import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Mapping

from .database import DatabaseManager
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
class KeywordSearchResult:
    message: MessageRecord
    rank: float
    snippet: str | None


class KeywordSearchService:
    def __init__(self, database_manager: DatabaseManager | None = None) -> None:
        self._database_manager = database_manager or DatabaseManager()
        self._message_repository = MessageRepository(self._database_manager)

    def keyword_search(
        self,
        query: str,
        limit: int = 10,
        *,
        filters: Mapping[str, Any] | None = None,
        snippet_tokens: int = 12,
    ) -> list[KeywordSearchResult]:
        normalized_query = (query or "").strip()
        if not normalized_query:
            return []

        if limit <= 0:
            return []

        if snippet_tokens <= 0:
            raise ValueError("snippet_tokens must be a positive integer")

        sql_filter_clauses, sql_filter_params, metadata_filters = self._build_filters(
            filters
        )
        where_filters = ""
        if sql_filter_clauses:
            where_filters = " AND " + " AND ".join(sql_filter_clauses)

        sql = (
            "SELECT "
            "m.id AS message_id, "
            "m.metadata_json AS metadata_json, "
            "bm25(messages_fts) AS rank, "
            "snippet(messages_fts, 1, '<b>', '</b>', '...', :snippet_tokens) AS snippet "
            "FROM messages_fts "
            "JOIN messages AS m ON m.rowid = messages_fts.rowid "
            "WHERE messages_fts MATCH :fts_query"
            + where_filters
            + " ORDER BY rank ASC, COALESCE(m.message_timestamp, m.created_at) DESC LIMIT :limit"
        )

        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            try:
                rows = connection.execute(
                    sql,
                    {
                        "fts_query": normalized_query,
                        "limit": limit,
                        "snippet_tokens": snippet_tokens,
                        **sql_filter_params,
                    },
                ).fetchall()
            except sqlite3.OperationalError as exc:
                message = str(exc).lower()
                if "fts" in message or "match" in message:
                    raise ValueError(f"Invalid full-text query: {query}") from exc
                raise

        results: list[KeywordSearchResult] = []
        for row in rows:
            metadata = self._parse_metadata_json(row["metadata_json"])
            if not self._matches_metadata_filters(metadata, metadata_filters):
                continue

            message = self._message_repository.get_by_id(row["message_id"])
            if message is None:
                continue

            results.append(
                KeywordSearchResult(
                    message=message,
                    rank=float(row["rank"]),
                    snippet=row["snippet"],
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
                raise ValueError(f"Unsupported keyword search filter: {key}")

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


def keyword_search(
    query: str,
    limit: int = 10,
    *,
    filters: Mapping[str, Any] | None = None,
    snippet_tokens: int = 12,
    database_manager: DatabaseManager | None = None,
) -> list[KeywordSearchResult]:
    service = KeywordSearchService(database_manager)
    return service.keyword_search(
        query,
        limit,
        filters=filters,
        snippet_tokens=snippet_tokens,
    )
