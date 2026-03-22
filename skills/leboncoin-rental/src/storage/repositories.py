from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from uuid import uuid4

from ..models import Message, PropertyListing
from .database import DatabaseManager


_MESSAGE_COLUMNS = (
    "id",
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
    "raw_text",
    "normalized_text",
    "language",
    "message_timestamp",
    "is_unread",
    "extraction_confidence",
    "embedding",
    "metadata_json",
    "created_at",
    "updated_at",
)

_PROPERTY_LISTING_COLUMNS = (
    "id",
    "platform",
    "external_listing_id",
    "title",
    "city",
    "postal_code",
    "address",
    "rent_amount",
    "charges_amount",
    "currency",
    "area_sqm",
    "rooms",
    "furnished",
    "availability_date",
    "status",
    "listing_url",
    "metadata_json",
    "created_at",
    "updated_at",
)

_PROPERTY_UPDATABLE_FIELDS = {
    "platform",
    "external_listing_id",
    "title",
    "city",
    "postal_code",
    "address",
    "rent_amount",
    "charges_amount",
    "currency",
    "area_sqm",
    "rooms",
    "furnished",
    "availability_date",
    "status",
    "listing_url",
    "metadata",
}

_UPSERT_MUTABLE_COLUMNS = (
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
    "raw_text",
    "normalized_text",
    "language",
    "message_timestamp",
    "is_unread",
    "extraction_confidence",
    "embedding",
    "metadata_json",
)

_UPDATABLE_FIELDS = {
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
    "raw_text",
    "normalized_text",
    "language",
    "message_timestamp",
    "is_unread",
    "extraction_confidence",
    "embedding",
    "metadata",
}


@dataclass(frozen=True)
class MessageRecord:
    id: str
    platform: str
    external_message_id: str | None
    thread_id: str | None
    user_id: str | None
    property_listing_id: str | None
    rental_id: str | None
    sender_name: str | None
    age: int | None
    gender: str | None
    work_school: str | None
    guarantor: str | None
    move_in_date: str | None
    rental_duration: str | None
    raw_text: str
    normalized_text: str | None
    language: str | None
    message_timestamp: str | None
    is_unread: bool
    extraction_confidence: float | None
    embedding: bytes | None
    metadata: dict[str, Any]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PropertyListingRecord:
    id: str
    platform: str
    external_listing_id: str | None
    title: str
    city: str | None
    postal_code: str | None
    address: str | None
    rent_amount: float | None
    charges_amount: float | None
    currency: str
    area_sqm: float | None
    rooms: int | None
    furnished: bool
    availability_date: str | None
    status: str
    listing_url: str | None
    metadata: dict[str, Any]
    created_at: str
    updated_at: str


def _parse_metadata_json(metadata_raw: str | None) -> dict[str, Any]:
    if not metadata_raw:
        return {}

    try:
        parsed = json.loads(metadata_raw)
    except json.JSONDecodeError:
        return {}

    if isinstance(parsed, dict):
        return parsed
    return {}


def _row_to_message_record(row: sqlite3.Row) -> MessageRecord:
    return MessageRecord(
        id=row["id"],
        platform=row["platform"],
        external_message_id=row["external_message_id"],
        thread_id=row["thread_id"],
        user_id=row["user_id"],
        property_listing_id=row["property_listing_id"],
        rental_id=row["rental_id"],
        sender_name=row["sender_name"],
        age=row["age"],
        gender=row["gender"],
        work_school=row["work_school"],
        guarantor=row["guarantor"],
        move_in_date=row["move_in_date"],
        rental_duration=row["rental_duration"],
        raw_text=row["raw_text"],
        normalized_text=row["normalized_text"],
        language=row["language"],
        message_timestamp=row["message_timestamp"],
        is_unread=bool(row["is_unread"]),
        extraction_confidence=row["extraction_confidence"],
        embedding=row["embedding"],
        metadata=_parse_metadata_json(row["metadata_json"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class MessageRepository:
    def __init__(self, database_manager: DatabaseManager | None = None) -> None:
        self._database_manager = database_manager or DatabaseManager()

    def create(
        self,
        message: Message,
        *,
        message_id: str | None = None,
        user_id: str | None = None,
        property_listing_id: str | None = None,
        rental_id: str | None = None,
        embedding: bytes | None = None,
    ) -> MessageRecord:
        payload = self._build_insert_params(
            message,
            message_id=message_id,
            user_id=user_id,
            property_listing_id=property_listing_id,
            rental_id=rental_id,
            embedding=embedding,
        )

        sql = (
            "INSERT INTO messages ("
            + ", ".join(
                col
                for col in _MESSAGE_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ") VALUES ("
            + ", ".join(
                f":{col}"
                for col in _MESSAGE_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ")"
        )

        with self._database_manager.connect() as connection:
            connection.execute(sql, payload)

        created = self.get_by_id(payload["id"])
        if created is None:
            raise RuntimeError("Inserted message could not be read back")
        return created

    def get_by_id(self, message_id: str) -> MessageRecord | None:
        return self._fetch_one(
            "SELECT "
            + ", ".join(_MESSAGE_COLUMNS)
            + " FROM messages WHERE id = :message_id",
            {"message_id": message_id},
        )

    def get_by_external_id(
        self, external_message_id: str, *, platform: str = "leboncoin"
    ) -> MessageRecord | None:
        return self._fetch_one(
            "SELECT "
            + ", ".join(_MESSAGE_COLUMNS)
            + " FROM messages WHERE platform = :platform AND external_message_id = :external_message_id",
            {
                "platform": platform,
                "external_message_id": external_message_id,
            },
        )

    def list_messages(
        self,
        *,
        thread_id: str | None = None,
        unread_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MessageRecord]:
        if limit <= 0:
            return []

        clauses: list[str] = []
        params: dict[str, Any] = {
            "limit": limit,
            "offset": max(offset, 0),
        }

        if thread_id is not None:
            clauses.append("thread_id = :thread_id")
            params["thread_id"] = thread_id

        if unread_only:
            clauses.append("is_unread = 1")

        where_clause = ""
        if clauses:
            where_clause = " WHERE " + " AND ".join(clauses)

        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT "
                + ", ".join(_MESSAGE_COLUMNS)
                + " FROM messages"
                + where_clause
                + " ORDER BY COALESCE(message_timestamp, created_at) DESC LIMIT :limit OFFSET :offset",
                params,
            ).fetchall()

        return [self._row_to_record(row) for row in rows]

    def count_messages(
        self,
        *,
        thread_id: str | None = None,
        unread_only: bool = False,
    ) -> int:
        clauses: list[str] = []
        params: dict[str, Any] = {}

        if thread_id is not None:
            clauses.append("thread_id = :thread_id")
            params["thread_id"] = thread_id

        if unread_only:
            clauses.append("is_unread = 1")

        where_clause = ""
        if clauses:
            where_clause = " WHERE " + " AND ".join(clauses)

        with self._database_manager.connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM messages" + where_clause,
                params,
            ).fetchone()

        if row is None:
            return 0
        return int(row[0])

    def list_by_thread(
        self,
        thread_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MessageRecord]:
        if limit <= 0:
            return []

        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT "
                + ", ".join(_MESSAGE_COLUMNS)
                + " FROM messages WHERE thread_id = :thread_id "
                "ORDER BY COALESCE(message_timestamp, created_at) DESC LIMIT :limit OFFSET :offset",
                {
                    "thread_id": thread_id,
                    "limit": limit,
                    "offset": max(offset, 0),
                },
            ).fetchall()

        return [self._row_to_record(row) for row in rows]

    def update_fields(self, message_id: str, **changes: Any) -> MessageRecord | None:
        if not changes:
            return self.get_by_id(message_id)

        unknown_fields = set(changes) - _UPDATABLE_FIELDS
        if unknown_fields:
            unknown = ", ".join(sorted(unknown_fields))
            raise ValueError(f"Unsupported message update field(s): {unknown}")

        normalized_changes: dict[str, Any] = {}
        for key, value in changes.items():
            if key == "metadata":
                normalized_changes["metadata_json"] = self._serialize_metadata(value)
                continue
            if key == "is_unread" and value is not None:
                normalized_changes[key] = int(bool(value))
                continue
            normalized_changes[key] = value

        assignments = ", ".join(f"{field} = :{field}" for field in normalized_changes)
        sql = (
            f"UPDATE messages SET {assignments}, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id = :message_id"
        )
        params = {"message_id": message_id, **normalized_changes}

        with self._database_manager.connect() as connection:
            cursor = connection.execute(sql, params)
            if cursor.rowcount == 0:
                return None

        return self.get_by_id(message_id)

    def delete(self, message_id: str) -> bool:
        with self._database_manager.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM messages WHERE id = :message_id",
                {"message_id": message_id},
            )
            return cursor.rowcount > 0

    def insert_many(
        self,
        messages: Sequence[Message],
        *,
        ignore_external_conflicts: bool = False,
    ) -> list[MessageRecord]:
        if not messages:
            return []

        rows = [self._build_insert_params(message) for message in messages]

        sql = (
            "INSERT INTO messages ("
            + ", ".join(
                col
                for col in _MESSAGE_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ") VALUES ("
            + ", ".join(
                f":{col}"
                for col in _MESSAGE_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ")"
        )
        if ignore_external_conflicts:
            sql += " ON CONFLICT(platform, external_message_id) DO NOTHING"

        with self._database_manager.connect() as connection:
            connection.executemany(sql, rows)

        return self._resolve_batch_records(rows)

    def upsert_many(self, messages: Sequence[Message]) -> list[MessageRecord]:
        if not messages:
            return []

        rows: list[dict[str, Any]] = []
        for message in messages:
            if not message.external_message_id:
                raise ValueError(
                    "upsert_many requires external_message_id for all messages"
                )
            rows.append(self._build_insert_params(message))

        mutable_assignments = ", ".join(
            f"{column} = excluded.{column}" for column in _UPSERT_MUTABLE_COLUMNS
        )
        sql = (
            "INSERT INTO messages ("
            + ", ".join(
                col
                for col in _MESSAGE_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ") VALUES ("
            + ", ".join(
                f":{col}"
                for col in _MESSAGE_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ") ON CONFLICT(platform, external_message_id) DO UPDATE SET "
            + mutable_assignments
            + ", updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
        )

        with self._database_manager.connect() as connection:
            connection.executemany(sql, rows)

        records: list[MessageRecord] = []
        for row in rows:
            external_message_id = row["external_message_id"]
            if not external_message_id:
                continue
            record = self.get_by_external_id(
                external_message_id,
                platform=row["platform"],
            )
            if record is not None:
                records.append(record)
        return records

    def _resolve_batch_records(
        self, rows: Sequence[Mapping[str, Any]]
    ) -> list[MessageRecord]:
        resolved: list[MessageRecord] = []
        for row in rows:
            message_id = row["id"]
            record = self.get_by_id(message_id)
            if record is not None:
                resolved.append(record)
                continue

            external_message_id = row.get("external_message_id")
            platform = row.get("platform", "leboncoin")
            if external_message_id is None:
                continue

            by_external = self.get_by_external_id(
                external_message_id,
                platform=platform,
            )
            if by_external is not None:
                resolved.append(by_external)

        return resolved

    def _fetch_one(self, sql: str, params: Mapping[str, Any]) -> MessageRecord | None:
        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(sql, params).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def _build_insert_params(
        self,
        message: Message,
        *,
        message_id: str | None = None,
        user_id: str | None = None,
        property_listing_id: str | None = None,
        rental_id: str | None = None,
        embedding: bytes | None = None,
    ) -> dict[str, Any]:
        payload = message.model_dump()
        metadata = payload.get("metadata")
        return {
            "id": message_id or str(uuid4()),
            "platform": payload.get("platform", "leboncoin"),
            "external_message_id": payload.get("external_message_id"),
            "thread_id": payload.get("thread_id"),
            "user_id": user_id,
            "property_listing_id": property_listing_id,
            "rental_id": rental_id,
            "sender_name": payload.get("sender_name"),
            "age": payload.get("age"),
            "gender": payload.get("gender"),
            "work_school": payload.get("work_school"),
            "guarantor": payload.get("guarantor"),
            "move_in_date": payload.get("move_in_date"),
            "rental_duration": payload.get("rental_duration"),
            "raw_text": payload["raw_text"],
            "normalized_text": payload.get("normalized_text"),
            "language": payload.get("language"),
            "message_timestamp": payload.get("message_timestamp"),
            "is_unread": int(bool(payload.get("is_unread", True))),
            "extraction_confidence": payload.get("extraction_confidence"),
            "embedding": embedding,
            "metadata_json": self._serialize_metadata(metadata),
        }

    def _serialize_metadata(self, metadata: Any) -> str | None:
        if metadata is None:
            return None
        if isinstance(metadata, str):
            return metadata
        if not isinstance(metadata, Mapping):
            raise ValueError("metadata must be a mapping, string, or None")
        return json.dumps(metadata, separators=(",", ":"), sort_keys=True)

    def _row_to_record(self, row: sqlite3.Row) -> MessageRecord:
        return _row_to_message_record(row)


class PropertyListingRepository:
    def __init__(self, database_manager: DatabaseManager | None = None) -> None:
        self._database_manager = database_manager or DatabaseManager()

    def create(
        self,
        listing: PropertyListing,
        *,
        listing_id: str | None = None,
    ) -> PropertyListingRecord:
        payload = self._build_insert_params(listing, listing_id=listing_id)
        sql = (
            "INSERT INTO property_listings ("
            + ", ".join(
                col
                for col in _PROPERTY_LISTING_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ") VALUES ("
            + ", ".join(
                f":{col}"
                for col in _PROPERTY_LISTING_COLUMNS
                if col not in {"created_at", "updated_at"}
            )
            + ")"
        )

        with self._database_manager.connect() as connection:
            connection.execute(sql, payload)

        created = self.get_by_id(payload["id"])
        if created is None:
            raise RuntimeError("Inserted property listing could not be read back")
        return created

    def get_by_id(self, listing_id: str) -> PropertyListingRecord | None:
        return self._fetch_one(
            "SELECT "
            + ", ".join(_PROPERTY_LISTING_COLUMNS)
            + " FROM property_listings WHERE id = :listing_id",
            {"listing_id": listing_id},
        )

    def get_by_external_id(
        self,
        external_listing_id: str,
        *,
        platform: str = "leboncoin",
    ) -> PropertyListingRecord | None:
        return self._fetch_one(
            "SELECT "
            + ", ".join(_PROPERTY_LISTING_COLUMNS)
            + " FROM property_listings "
            "WHERE platform = :platform AND external_listing_id = :external_listing_id",
            {
                "platform": platform,
                "external_listing_id": external_listing_id,
            },
        )

    def list_listings(
        self,
        *,
        status: str | None = None,
        city: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[PropertyListingRecord]:
        if limit <= 0:
            return []

        clauses: list[str] = []
        params: dict[str, Any] = {
            "limit": limit,
            "offset": max(offset, 0),
        }

        if status is not None:
            clauses.append("status = :status")
            params["status"] = status

        if city is not None:
            clauses.append("city = :city")
            params["city"] = city

        where_clause = ""
        if clauses:
            where_clause = " WHERE " + " AND ".join(clauses)

        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT "
                + ", ".join(_PROPERTY_LISTING_COLUMNS)
                + " FROM property_listings"
                + where_clause
                + " ORDER BY updated_at DESC LIMIT :limit OFFSET :offset",
                params,
            ).fetchall()

        return [self._row_to_record(row) for row in rows]

    def update_fields(
        self,
        listing_id: str,
        **changes: Any,
    ) -> PropertyListingRecord | None:
        if not changes:
            return self.get_by_id(listing_id)

        unknown_fields = set(changes) - _PROPERTY_UPDATABLE_FIELDS
        if unknown_fields:
            unknown = ", ".join(sorted(unknown_fields))
            raise ValueError(f"Unsupported property listing update field(s): {unknown}")

        normalized_changes: dict[str, Any] = {}
        for key, value in changes.items():
            if key == "metadata":
                normalized_changes["metadata_json"] = self._serialize_metadata(value)
                continue
            if key == "furnished" and value is not None:
                normalized_changes[key] = int(bool(value))
                continue
            normalized_changes[key] = value

        assignments = ", ".join(f"{field} = :{field}" for field in normalized_changes)
        sql = (
            f"UPDATE property_listings SET {assignments}, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id = :listing_id"
        )
        params = {"listing_id": listing_id, **normalized_changes}

        with self._database_manager.connect() as connection:
            cursor = connection.execute(sql, params)
            if cursor.rowcount == 0:
                return None

        return self.get_by_id(listing_id)

    def delete(self, listing_id: str) -> bool:
        with self._database_manager.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM property_listings WHERE id = :listing_id",
                {"listing_id": listing_id},
            )
            return cursor.rowcount > 0

    def attach_to_message(self, message_id: str, listing_id: str | None) -> bool:
        if listing_id is not None and self.get_by_id(listing_id) is None:
            raise ValueError(f"Unknown property listing id: {listing_id}")

        with self._database_manager.connect() as connection:
            cursor = connection.execute(
                "UPDATE messages "
                "SET property_listing_id = :listing_id, "
                "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE id = :message_id",
                {
                    "listing_id": listing_id,
                    "message_id": message_id,
                },
            )
            return cursor.rowcount > 0

    def get_for_message(self, message_id: str) -> PropertyListingRecord | None:
        return self._fetch_one(
            "SELECT "
            + ", ".join(f"p.{column}" for column in _PROPERTY_LISTING_COLUMNS)
            + " FROM property_listings p "
            "INNER JOIN messages m ON m.property_listing_id = p.id "
            "WHERE m.id = :message_id",
            {"message_id": message_id},
        )

    def list_message_associations(
        self,
        listing_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MessageRecord]:
        if limit <= 0:
            return []

        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT " + ", ".join(_MESSAGE_COLUMNS) + " FROM messages "
                "WHERE property_listing_id = :listing_id "
                "ORDER BY COALESCE(message_timestamp, created_at) DESC "
                "LIMIT :limit OFFSET :offset",
                {
                    "listing_id": listing_id,
                    "limit": limit,
                    "offset": max(offset, 0),
                },
            ).fetchall()

        return [_row_to_message_record(row) for row in rows]

    def _fetch_one(
        self,
        sql: str,
        params: Mapping[str, Any],
    ) -> PropertyListingRecord | None:
        with self._database_manager.connect() as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(sql, params).fetchone()

        if row is None:
            return None
        return self._row_to_record(row)

    def _build_insert_params(
        self,
        listing: PropertyListing,
        *,
        listing_id: str | None = None,
    ) -> dict[str, Any]:
        payload = listing.model_dump()
        metadata = payload.get("metadata")
        return {
            "id": listing_id or str(uuid4()),
            "platform": payload.get("platform", "leboncoin"),
            "external_listing_id": payload.get("external_listing_id"),
            "title": payload["title"],
            "city": payload.get("city"),
            "postal_code": payload.get("postal_code"),
            "address": payload.get("address"),
            "rent_amount": payload.get("rent_amount"),
            "charges_amount": payload.get("charges_amount"),
            "currency": payload.get("currency", "EUR"),
            "area_sqm": payload.get("area_sqm"),
            "rooms": payload.get("rooms"),
            "furnished": int(bool(payload.get("furnished", False))),
            "availability_date": payload.get("availability_date"),
            "status": payload.get("status", "active"),
            "listing_url": payload.get("listing_url"),
            "metadata_json": self._serialize_metadata(metadata),
        }

    def _serialize_metadata(self, metadata: Any) -> str | None:
        if metadata is None:
            return None
        if isinstance(metadata, str):
            return metadata
        if not isinstance(metadata, Mapping):
            raise ValueError("metadata must be a mapping, string, or None")
        return json.dumps(metadata, separators=(",", ":"), sort_keys=True)

    def _row_to_record(self, row: sqlite3.Row) -> PropertyListingRecord:
        return PropertyListingRecord(
            id=row["id"],
            platform=row["platform"],
            external_listing_id=row["external_listing_id"],
            title=row["title"],
            city=row["city"],
            postal_code=row["postal_code"],
            address=row["address"],
            rent_amount=row["rent_amount"],
            charges_amount=row["charges_amount"],
            currency=row["currency"],
            area_sqm=row["area_sqm"],
            rooms=row["rooms"],
            furnished=bool(row["furnished"]),
            availability_date=row["availability_date"],
            status=row["status"],
            listing_url=row["listing_url"],
            metadata=_parse_metadata_json(row["metadata_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
