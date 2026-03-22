from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any, Literal, Mapping

from src.storage.database import DatabaseManager
from src.llm.reply_generator import ReplyGenerationCallable, generate_reply_candidates  # pyright: ignore[reportMissingImports]
from src.llm.reply_prompts import build_french_reply_generation_prompt
from src.storage.repositories import (
    MessageRecord,
    MessageRepository,
    PropertyListingRecord,
    PropertyListingRepository,
)
from src.services.template_service import resolve_active_reply_template

_DEFAULT_TEMPLATE_KEY = "standard_reply_v1"
_DEFAULT_LANGUAGE = "fr"
_RECENT_THREAD_WINDOW = 6
_RECENT_CONTEXT_LIMIT = 320


@dataclass(frozen=True)
class ReplyTemplateContext:
    template_key: str
    title: str
    language: str
    category: str | None
    tone: str | None
    content: str
    variables: dict[str, Any]
    source: str


@dataclass(frozen=True)
class ReplyDraft:
    message_id: str
    thread_id: str | None
    template_key: str
    template_source: str
    language: str
    prompt: str
    reply_text: str
    context: dict[str, str]
    candidate_replies: tuple[str, ...] = ()


ReplyConfirmationState = Literal["pending", "confirmed", "cancelled", "edited"]


@dataclass(frozen=True)
class ReplyConfirmation:
    message_id: str
    thread_id: str | None
    draft_text: str
    state: ReplyConfirmationState
    final_reply_text: str


def start_reply_confirmation(draft: ReplyDraft) -> ReplyConfirmation:
    normalized_text = draft.reply_text.strip()
    if not normalized_text:
        raise ValueError("Draft reply text cannot be empty")

    return ReplyConfirmation(
        message_id=draft.message_id,
        thread_id=draft.thread_id,
        draft_text=normalized_text,
        state="pending",
        final_reply_text=normalized_text,
    )


def confirm_reply(confirmation: ReplyConfirmation) -> ReplyConfirmation:
    _ensure_transition_allowed(confirmation.state, target_state="confirmed")
    return replace(confirmation, state="confirmed")


def cancel_reply(confirmation: ReplyConfirmation) -> ReplyConfirmation:
    _ensure_transition_allowed(confirmation.state, target_state="cancelled")
    return replace(confirmation, state="cancelled")


def replace_reply(
    confirmation: ReplyConfirmation,
    *,
    replacement_text: str,
) -> ReplyConfirmation:
    _ensure_transition_allowed(confirmation.state, target_state="edited")
    normalized_text = replacement_text.strip()
    if not normalized_text:
        raise ValueError("Replacement reply text cannot be empty")

    return replace(
        confirmation,
        state="edited",
        final_reply_text=normalized_text,
    )


def is_reply_ready_for_send(confirmation: ReplyConfirmation) -> bool:
    return confirmation.state == "confirmed"


def _ensure_transition_allowed(
    current_state: ReplyConfirmationState,
    *,
    target_state: ReplyConfirmationState,
) -> None:
    if current_state in {"confirmed", "cancelled"}:
        raise ValueError(
            "Cannot transition reply confirmation from "
            f"{current_state!r} to {target_state!r}"
        )


def generate_reply(
    message_id: str,
    *,
    message_repository: MessageRepository | None = None,
    database_manager: DatabaseManager | None = None,
    template_key: str = _DEFAULT_TEMPLATE_KEY,
    language: str = _DEFAULT_LANGUAGE,
    generation_callable: ReplyGenerationCallable | None = None,
) -> ReplyDraft:
    repository = message_repository or MessageRepository(
        database_manager=database_manager
    )
    record = repository.get_by_id(message_id)
    if record is None:
        raise ValueError(f"Message not found: {message_id}")

    property_repository = PropertyListingRepository(database_manager=database_manager)
    property_listing = _resolve_property_listing(
        message=record,
        property_repository=property_repository,
    )
    thread_history = _resolve_recent_thread_history(
        message=record,
        message_repository=repository,
    )

    template_context = load_reply_template_context(
        template_key=template_key,
        language=language,
        database_manager=database_manager,
    )
    generation_context = build_reply_generation_context(
        record,
        property_listing=property_listing,
        recent_thread_messages=thread_history,
    )
    reply_text, prompt, candidate_replies = generate_reply_draft_text(
        template_content=template_context.content,
        context=generation_context,
        generation_callable=generation_callable,
    )

    return ReplyDraft(
        message_id=record.id,
        thread_id=record.thread_id,
        template_key=template_context.template_key,
        template_source=template_context.source,
        language=template_context.language,
        prompt=prompt,
        reply_text=reply_text,
        context=generation_context,
        candidate_replies=candidate_replies,
    )


def load_reply_template_context(
    *,
    template_key: str = _DEFAULT_TEMPLATE_KEY,
    language: str = _DEFAULT_LANGUAGE,
    database_manager: DatabaseManager | None = None,
) -> ReplyTemplateContext:
    template = resolve_active_reply_template(
        template_key=template_key,
        language=language,
        database_manager=database_manager,
        auto_seed=True,
    )

    if template is None:
        return _default_template(template_key=template_key, language=language)

    return ReplyTemplateContext(
        template_key=template.template_key,
        title=template.title,
        language=template.language,
        category=template.category,
        tone=template.tone,
        content=template.content,
        variables=template.variables,
        source="database",
    )


def build_reply_generation_context(
    message: MessageRecord,
    *,
    property_listing: PropertyListingRecord | None = None,
    recent_thread_messages: list[MessageRecord] | None = None,
) -> dict[str, str]:
    salutation_name = (message.sender_name or "").strip()
    listing = _extract_listing_context(message, property_listing=property_listing)
    property_details = _build_property_details_line(property_listing)
    profile_line = _build_profile_line(message)
    move_in_line = _build_move_in_line(message)
    requested_date = (message.move_in_date or "").strip() or "date a convenir"
    template_name = salutation_name or "Madame, Monsieur"
    conversation_context = _build_recent_conversation_context(
        current_message=message,
        recent_thread_messages=recent_thread_messages or [],
    )

    context = {
        "name": template_name,
        "property": listing,
        "date": requested_date,
        "salutation_name": salutation_name,
        "property_listing": listing,
        "profile_line": profile_line,
        "move_in_line": move_in_line,
        "message_summary": _summarize_message(message.raw_text),
        "property_details": property_details,
        "conversation_context": conversation_context,
        "signature": "Cordialement,",
    }

    if not salutation_name:
        context["opening_line"] = "Bonjour,"
    else:
        context["opening_line"] = f"Bonjour {salutation_name},"

    return context


def _default_template(*, template_key: str, language: str) -> ReplyTemplateContext:
    return ReplyTemplateContext(
        template_key=template_key,
        title="Réponse standard - premier contact",
        language=language,
        category="standard",
        tone="professionnel",
        content=(
            "{opening_line}\n\n"
            "Merci pour votre message concernant {property_listing}.\n"
            "{profile_line}\n"
            "{move_in_line}\n"
            "Si vous le souhaitez, je peux vous proposer un créneau pour échanger ou organiser une visite.\n\n"
            "{signature}"
        ),
        variables={
            "required": [
                "opening_line",
                "property_listing",
                "profile_line",
                "move_in_line",
                "signature",
            ]
        },
        source="built_in",
    )


def _extract_listing_context(
    message: MessageRecord,
    *,
    property_listing: PropertyListingRecord | None = None,
) -> str:
    if property_listing is not None:
        title = property_listing.title.strip()
        city = (property_listing.city or "").strip()
        if city and city.lower() not in title.lower():
            return f"{title} ({city})"
        return title

    metadata = message.metadata if isinstance(message.metadata, Mapping) else {}

    for key in ("property_listing", "parsed_property_listing"):
        value = metadata.get(key)
        if value is None:
            continue
        normalized = str(value).strip()
        if normalized:
            return normalized
    return "le logement"


def _build_property_details_line(property_listing: PropertyListingRecord | None) -> str:
    if property_listing is None:
        return ""

    details: list[str] = []
    if property_listing.rent_amount is not None:
        details.append(
            f"loyer: {_format_number(property_listing.rent_amount)} {property_listing.currency}"
        )
    if property_listing.charges_amount is not None:
        details.append(
            f"charges: {_format_number(property_listing.charges_amount)} {property_listing.currency}"
        )
    if property_listing.area_sqm is not None:
        details.append(f"surface: {_format_number(property_listing.area_sqm)} m2")
    if property_listing.rooms is not None:
        details.append(f"pieces: {property_listing.rooms}")
    if property_listing.availability_date:
        details.append(f"disponible: {property_listing.availability_date}")
    if property_listing.status:
        details.append(f"statut: {property_listing.status}")

    if not details:
        return ""

    return "Contexte logement: " + ", ".join(details) + "."


def _build_profile_line(message: MessageRecord) -> str:
    chunks: list[str] = []
    if message.age is not None:
        chunks.append(f"age: {message.age} ans")
    if message.work_school:
        chunks.append(f"situation: {message.work_school}")
    if message.guarantor:
        chunks.append(f"garantie: {message.guarantor}")

    if not chunks:
        return "Merci pour les informations partagées dans votre message."

    return "Récapitulatif de votre profil: " + ", ".join(chunks) + "."


def _build_move_in_line(message: MessageRecord) -> str:
    if message.move_in_date and message.rental_duration:
        return (
            "Vous mentionnez une entrée dans les lieux le "
            f"{message.move_in_date} pour {message.rental_duration}."
        )
    if message.move_in_date:
        return f"Vous mentionnez une entrée dans les lieux le {message.move_in_date}."
    if message.rental_duration:
        return f"Vous mentionnez une durée de location de {message.rental_duration}."
    return "N'hésitez pas à préciser votre date d'entrée souhaitée et la durée de location."


def _summarize_message(raw_text: str, *, max_length: int = 160) -> str:
    compact = " ".join(raw_text.split())
    if not compact:
        return "(message vide)"
    if len(compact) <= max_length:
        return compact
    return compact[: max(0, max_length - 3)].rstrip() + "..."


def _resolve_property_listing(
    *,
    message: MessageRecord,
    property_repository: PropertyListingRepository,
) -> PropertyListingRecord | None:
    listing = property_repository.get_for_message(message.id)
    if listing is not None:
        return listing
    if message.property_listing_id:
        return property_repository.get_by_id(message.property_listing_id)
    return None


def _format_number(value: float | int) -> str:
    as_float = float(value)
    if as_float.is_integer():
        return str(int(as_float))
    return str(as_float)


def _resolve_recent_thread_history(
    *,
    message: MessageRecord,
    message_repository: MessageRepository,
) -> list[MessageRecord]:
    thread_id = (message.thread_id or "").strip()
    if not thread_id:
        return []
    history = message_repository.list_by_thread(
        thread_id,
        limit=_RECENT_THREAD_WINDOW,
    )
    return [item for item in history if item.id != message.id]


def _build_recent_conversation_context(
    *,
    current_message: MessageRecord,
    recent_thread_messages: list[MessageRecord],
) -> str:
    if not recent_thread_messages:
        return ""

    entries: list[str] = []
    budget = _RECENT_CONTEXT_LIMIT
    current_sender = (current_message.sender_name or "").strip().lower()

    for message in recent_thread_messages:
        summary = _summarize_message(message.raw_text, max_length=90)
        sender = (message.sender_name or "").strip()
        role = "proprietaire"
        if sender and sender.lower() == current_sender:
            role = "candidat"
        elif sender:
            role = sender

        chunk = f"{role}: {summary}"
        if len(chunk) > budget:
            break

        entries.append(chunk)
        budget -= len(chunk) + 3
        if budget <= 24:
            break

    if not entries:
        return ""

    return "Contexte recent: " + " | ".join(reversed(entries))


def generate_reply_draft_text(
    *,
    template_content: str,
    context: Mapping[str, str],
    generation_callable: ReplyGenerationCallable | None = None,
) -> tuple[str, str, tuple[str, ...]]:
    generation_result = generate_reply_candidates(
        template_content=template_content,
        context=context,
        generation_callable=generation_callable,
    )
    sanitized_candidates = tuple(
        _remove_repeated_sentences(candidate)
        for candidate in generation_result.candidates
        if candidate.strip()
    )
    unique_candidates: list[str] = []
    for candidate in sanitized_candidates:
        if candidate not in unique_candidates:
            unique_candidates.append(candidate)
    primary_reply = unique_candidates[0]
    return primary_reply, generation_result.prompt, tuple(unique_candidates)


def build_reply_generation_prompt(
    *,
    template_content: str,
    context: Mapping[str, str],
) -> str:
    return build_french_reply_generation_prompt(
        template_content=template_content,
        context=context,
    )


def _remove_repeated_sentences(reply_text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+", " ".join(reply_text.split()))
    unique: list[str] = []
    seen: set[str] = set()
    for part in parts:
        normalized = re.sub(r"\s+", " ", part).strip(" .,!?:;").lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(part.strip())
    return " ".join(unique).strip()
