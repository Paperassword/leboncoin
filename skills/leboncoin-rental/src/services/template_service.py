from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from string import Formatter
from typing import Any, Mapping
from uuid import uuid4

from src.storage.database import DatabaseManager

_DEFAULT_LANGUAGE = "fr"


@dataclass(frozen=True)
class ReplyTemplateEntry:
    id: str
    template_key: str
    title: str
    language: str
    category: str | None
    tone: str | None
    content: str
    variables: dict[str, Any]
    is_active: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class StarterTemplateDefinition:
    template_key: str
    title: str
    language: str
    category: str
    tone: str
    content: str
    variables: dict[str, Any]


STARTER_REPLY_TEMPLATES: tuple[StarterTemplateDefinition, ...] = (
    StarterTemplateDefinition(
        template_key="standard_reply_v1",
        title="Reponse standard - premier contact",
        language="fr",
        category="premier_contact",
        tone="professionnel",
        content=(
            "Bonjour {name},\n\n"
            "Merci pour votre message concernant {property}.\n"
            "Votre profil semble correspondre a ce que nous recherchons.\n"
            "Seriez-vous disponible pour un echange rapide le {date} ?\n\n"
            "Cordialement,"
        ),
        variables={
            "required": ["name", "property", "date"],
            "optional": ["documents", "visit_time"],
        },
    ),
    StarterTemplateDefinition(
        template_key="visit_proposal_v1",
        title="Proposition de visite",
        language="fr",
        category="visite",
        tone="professionnel",
        content=(
            "Bonjour {name},\n\n"
            "Merci pour votre interet pour {property}.\n"
            "Je peux vous proposer une visite le {date}.\n"
            "Dites-moi si ce creneau vous convient.\n\n"
            "Cordialement,"
        ),
        variables={"required": ["name", "property", "date"]},
    ),
    StarterTemplateDefinition(
        template_key="conditions_check_v1",
        title="Confirmation des conditions",
        language="fr",
        category="qualification",
        tone="neutre",
        content=(
            "Bonjour {name},\n\n"
            "Merci pour votre retour concernant {property}.\n"
            "Avant d'aller plus loin, pouvez-vous confirmer votre date d'entree souhaitee ({date}) "
            "et votre situation professionnelle ?\n\n"
            "Cordialement,"
        ),
        variables={"required": ["name", "property", "date"]},
    ),
    StarterTemplateDefinition(
        template_key="documents_request_v1",
        title="Demande de dossier",
        language="fr",
        category="dossier",
        tone="professionnel",
        content=(
            "Bonjour {name},\n\n"
            "Suite a votre interet pour {property}, merci de transmettre votre dossier complet "
            "(piece d'identite, justificatifs de revenus et garant) avant le {date}.\n\n"
            "Cordialement,"
        ),
        variables={
            "required": ["name", "property", "date"],
            "optional": ["documents"],
        },
    ),
    StarterTemplateDefinition(
        template_key="decline_polite_v1",
        title="Refus courtois",
        language="fr",
        category="refus",
        tone="courtois",
        content=(
            "Bonjour {name},\n\n"
            "Merci pour votre interet pour {property}.\n"
            "Apres etude des candidatures, nous ne pourrons pas donner suite a votre demande "
            "a partir du {date}.\n"
            "Nous vous souhaitons une bonne continuation dans vos recherches.\n\n"
            "Cordialement,"
        ),
        variables={"required": ["name", "property", "date"]},
    ),
)


def seed_starter_reply_templates(
    *, database_manager: DatabaseManager | None = None
) -> list[ReplyTemplateEntry]:
    manager = database_manager or DatabaseManager()

    with manager.connect() as connection:
        connection.row_factory = sqlite3.Row
        for template in STARTER_REPLY_TEMPLATES:
            connection.execute(
                "INSERT INTO reply_templates ("
                "id, template_key, title, language, category, tone, content, variables_json, is_active"
                ") VALUES (:id, :template_key, :title, :language, :category, :tone, :content, :variables_json, 1) "
                "ON CONFLICT(template_key) DO NOTHING",
                {
                    "id": _new_template_id(),
                    "template_key": template.template_key,
                    "title": template.title,
                    "language": template.language,
                    "category": template.category,
                    "tone": template.tone,
                    "content": template.content,
                    "variables_json": json.dumps(
                        _validate_variables_payload(
                            template.variables, template.content
                        ),
                        ensure_ascii=True,
                    ),
                },
            )

    return list_reply_templates(database_manager=manager)


def create_reply_template(
    *,
    template_key: str,
    title: str,
    content: str,
    language: str = _DEFAULT_LANGUAGE,
    category: str | None = None,
    tone: str | None = None,
    variables: Mapping[str, Any] | None = None,
    is_active: bool = True,
    database_manager: DatabaseManager | None = None,
) -> ReplyTemplateEntry:
    manager = database_manager or DatabaseManager()
    normalized_key = _normalize_text(template_key, field_name="template_key")
    normalized_title = _normalize_text(title, field_name="title")
    normalized_content = _normalize_text(content, field_name="content")
    normalized_language = _normalize_text(language, field_name="language")
    validated_variables = _validate_variables_payload(
        variables or {}, normalized_content
    )

    with manager.connect() as connection:
        connection.execute(
            "INSERT INTO reply_templates ("
            "id, template_key, title, language, category, tone, content, variables_json, is_active"
            ") VALUES (:id, :template_key, :title, :language, :category, :tone, :content, :variables_json, :is_active)",
            {
                "id": _new_template_id(),
                "template_key": normalized_key,
                "title": normalized_title,
                "language": normalized_language,
                "category": _normalize_optional(category),
                "tone": _normalize_optional(tone),
                "content": normalized_content,
                "variables_json": json.dumps(validated_variables, ensure_ascii=True),
                "is_active": int(is_active),
            },
        )

    template = get_reply_template_by_key(
        template_key=normalized_key,
        database_manager=manager,
    )
    if template is None:
        raise RuntimeError(f"Template was not created: {normalized_key}")
    return template


def list_reply_templates(
    *,
    database_manager: DatabaseManager | None = None,
    language: str | None = None,
    include_inactive: bool = True,
) -> list[ReplyTemplateEntry]:
    manager = database_manager or DatabaseManager()
    query = (
        "SELECT id, template_key, title, language, category, tone, content, variables_json, is_active, created_at, updated_at "
        "FROM reply_templates"
    )
    predicates: list[str] = []
    params: dict[str, Any] = {}

    if language:
        predicates.append("language = :language")
        params["language"] = language.strip()
    if not include_inactive:
        predicates.append("is_active = 1")

    if predicates:
        query += " WHERE " + " AND ".join(predicates)
    query += " ORDER BY is_active DESC, language ASC, template_key ASC"

    with manager.connect() as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(query, params).fetchall()
    return [_row_to_template(row) for row in rows]


def update_reply_template(
    *,
    template_key: str,
    title: str | None = None,
    content: str | None = None,
    language: str | None = None,
    category: str | None = None,
    tone: str | None = None,
    variables: Mapping[str, Any] | None = None,
    is_active: bool | None = None,
    database_manager: DatabaseManager | None = None,
) -> ReplyTemplateEntry:
    manager = database_manager or DatabaseManager()
    current = get_reply_template_by_key(
        template_key=template_key,
        database_manager=manager,
    )
    if current is None:
        raise ValueError(f"Template not found: {template_key}")

    next_title = (
        _normalize_text(title, field_name="title")
        if title is not None
        else current.title
    )
    next_content = (
        _normalize_text(content, field_name="content")
        if content is not None
        else current.content
    )
    next_language = (
        _normalize_text(language, field_name="language")
        if language is not None
        else current.language
    )
    next_variables = _validate_variables_payload(
        variables if variables is not None else current.variables,
        next_content,
    )

    with manager.connect() as connection:
        connection.execute(
            "UPDATE reply_templates "
            "SET title = :title, language = :language, category = :category, tone = :tone, "
            "content = :content, variables_json = :variables_json, is_active = :is_active, "
            "updated_at = :updated_at "
            "WHERE template_key = :template_key",
            {
                "template_key": current.template_key,
                "title": next_title,
                "language": next_language,
                "category": _normalize_optional(category)
                if category is not None
                else current.category,
                "tone": _normalize_optional(tone) if tone is not None else current.tone,
                "content": next_content,
                "variables_json": json.dumps(next_variables, ensure_ascii=True),
                "is_active": int(is_active)
                if is_active is not None
                else int(current.is_active),
                "updated_at": _utc_now_iso(),
            },
        )

    updated = get_reply_template_by_key(
        template_key=current.template_key,
        database_manager=manager,
    )
    if updated is None:
        raise RuntimeError(f"Template was not updated: {current.template_key}")
    return updated


def delete_reply_template(
    *, template_key: str, database_manager: DatabaseManager | None = None
) -> bool:
    manager = database_manager or DatabaseManager()
    normalized_key = _normalize_text(template_key, field_name="template_key")

    with manager.connect() as connection:
        result = connection.execute(
            "DELETE FROM reply_templates WHERE template_key = :template_key",
            {"template_key": normalized_key},
        )
    return result.rowcount > 0


def get_reply_template_by_key(
    *, template_key: str, database_manager: DatabaseManager | None = None
) -> ReplyTemplateEntry | None:
    manager = database_manager or DatabaseManager()
    normalized_key = _normalize_text(template_key, field_name="template_key")

    with manager.connect() as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT id, template_key, title, language, category, tone, content, variables_json, is_active, created_at, updated_at "
            "FROM reply_templates WHERE template_key = :template_key LIMIT 1",
            {"template_key": normalized_key},
        ).fetchone()

    if row is None:
        return None
    return _row_to_template(row)


def resolve_active_reply_template(
    *,
    template_key: str,
    language: str = _DEFAULT_LANGUAGE,
    database_manager: DatabaseManager | None = None,
    auto_seed: bool = True,
) -> ReplyTemplateEntry | None:
    manager = database_manager or DatabaseManager()
    normalized_key = _normalize_text(template_key, field_name="template_key")
    normalized_language = _normalize_text(language, field_name="language")

    if auto_seed:
        seed_starter_reply_templates(database_manager=manager)

    with manager.connect() as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT id, template_key, title, language, category, tone, content, variables_json, is_active, created_at, updated_at "
            "FROM reply_templates "
            "WHERE template_key = :template_key AND language = :language AND is_active = 1 "
            "LIMIT 1",
            {
                "template_key": normalized_key,
                "language": normalized_language,
            },
        ).fetchone()

        if row is None and normalized_language != _DEFAULT_LANGUAGE:
            row = connection.execute(
                "SELECT id, template_key, title, language, category, tone, content, variables_json, is_active, created_at, updated_at "
                "FROM reply_templates "
                "WHERE template_key = :template_key AND language = :default_language AND is_active = 1 "
                "LIMIT 1",
                {
                    "template_key": normalized_key,
                    "default_language": _DEFAULT_LANGUAGE,
                },
            ).fetchone()

    if row is None:
        return None
    return _row_to_template(row)


def list_template_placeholders(content: str) -> list[str]:
    placeholders = {
        field_name
        for _, field_name, _, _ in Formatter().parse(content)
        if isinstance(field_name, str) and field_name
    }
    return sorted(placeholders)


def render_template_content(
    template_content: str,
    values: Mapping[str, Any],
) -> str:
    placeholders = list_template_placeholders(template_content)
    merged = {
        str(key): "" if value is None else str(value) for key, value in values.items()
    }
    for placeholder in placeholders:
        merged.setdefault(placeholder, "")
    return template_content.format_map(merged)


def _row_to_template(row: sqlite3.Row) -> ReplyTemplateEntry:
    return ReplyTemplateEntry(
        id=row["id"],
        template_key=row["template_key"],
        title=row["title"],
        language=row["language"],
        category=row["category"],
        tone=row["tone"],
        content=row["content"],
        variables=_parse_variables(row["variables_json"]),
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _parse_variables(raw_value: str | None) -> dict[str, Any]:
    if not raw_value:
        return {}
    try:
        payload = json.loads(raw_value)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return dict(payload)


def _validate_variables_payload(
    variables: Mapping[str, Any], template_content: str
) -> dict[str, Any]:
    payload = dict(variables)
    placeholders = list_template_placeholders(template_content)
    required = payload.get("required", [])
    if required:
        if not isinstance(required, list):
            raise ValueError("Template variables 'required' must be a list")
        unknown = sorted(
            item
            for item in required
            if isinstance(item, str) and item not in placeholders
        )
        if unknown:
            raise ValueError(
                "Template variables reference unknown placeholders: "
                + ", ".join(unknown)
            )
    payload["placeholders"] = placeholders
    return payload


def _normalize_text(value: str | None, *, field_name: str) -> str:
    if value is None:
        raise ValueError(f"{field_name} cannot be empty")
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} cannot be empty")
    return normalized


def _normalize_optional(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


def _new_template_id() -> str:
    return f"tpl-{uuid4().hex}"


def _utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
