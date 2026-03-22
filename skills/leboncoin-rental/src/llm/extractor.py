from __future__ import annotations

from datetime import date, datetime
import json
import re
from typing import Any, Callable, Mapping, cast

from src.llm.french_terms import normalize_french_text, normalize_rental_term
from src.llm.prompts import build_rental_message_extraction_prompt
from src.models import RenterInfo

ExtractionCallable = Callable[..., Any]

_EXPECTED_EXTRACTION_KEYS: tuple[str, ...] = (
    "property_listing",
    "name",
    "age",
    "gender",
    "work_school",
    "guarantor",
    "move_in_date",
    "rental_duration",
)


class ExtractionError(Exception):
    pass


class ExtractionInvocationError(ExtractionError):
    pass


class ExtractionParseError(ExtractionError):
    pass


class ExtractionValidationError(ExtractionError):
    pass


def extract_renter_info(
    text: str,
    *,
    listing_context: str | None = None,
    extraction_callable: ExtractionCallable | None = None,
) -> RenterInfo:
    message_text = (text or "").strip()
    if not message_text:
        raise ExtractionValidationError("text must not be empty")

    prompt = build_rental_message_extraction_prompt(
        message_text=message_text,
        listing_context=listing_context,
    )

    raw_payload: Mapping[str, Any]
    if extraction_callable is not None:
        raw_payload = _extract_with_callable(extraction_callable, prompt)
    else:
        raw_payload = _extract_with_local_heuristics(
            message_text=message_text,
            listing_context=listing_context,
        )

    parsed_payload = _coerce_llm_payload(raw_payload)
    renter_data = _coerce_renter_model_data(parsed_payload)
    renter_info = _build_renter_info(renter_data)
    _manual_validate_renter_info(renter_info)
    return renter_info


def _extract_with_callable(
    extraction_callable: ExtractionCallable,
    prompt: str,
) -> Mapping[str, Any]:
    try:
        extracted = extraction_callable(prompt=prompt, response_model=dict)
    except TypeError:
        try:
            extracted = extraction_callable(prompt)
        except Exception as exc:
            raise ExtractionInvocationError(
                "Structured extraction call failed"
            ) from exc
    except Exception as exc:
        raise ExtractionInvocationError("Structured extraction call failed") from exc

    if isinstance(extracted, str):
        try:
            extracted = json.loads(extracted)
        except json.JSONDecodeError as exc:
            raise ExtractionParseError(
                "Structured extraction output is not valid JSON"
            ) from exc

    if not isinstance(extracted, Mapping):
        raise ExtractionParseError("Structured extraction output must be an object")
    return extracted


def _coerce_llm_payload(payload: Mapping[str, Any]) -> dict[str, str]:
    missing = [key for key in _EXPECTED_EXTRACTION_KEYS if key not in payload]
    if missing:
        raise ExtractionParseError(
            f"Structured extraction output missing keys: {', '.join(missing)}"
        )

    result: dict[str, str] = {}
    for key in _EXPECTED_EXTRACTION_KEYS:
        value = payload.get(key, "")
        if value is None:
            value = ""
        result[key] = str(value).strip()

    return result


def _coerce_renter_model_data(payload: Mapping[str, str]) -> dict[str, Any]:
    age_value = _extract_age(payload.get("age", ""))

    return {
        "name": payload.get("name", "").strip(),
        "age": age_value,
        "gender": normalize_rental_term(payload.get("gender", ""), field="gender"),
        "work_school": normalize_rental_term(
            payload.get("work_school", ""), field="work_school"
        ),
        "guarantor": normalize_rental_term(
            payload.get("guarantor", ""), field="guarantor"
        ),
        "move_in_date": payload.get("move_in_date", "").strip(),
        "rental_duration": payload.get("rental_duration", "").strip(),
    }


def _build_renter_info(renter_data: Mapping[str, Any]) -> RenterInfo:
    model_validate = getattr(RenterInfo, "model_validate", None)
    if callable(model_validate):
        try:
            return cast(RenterInfo, model_validate(renter_data))
        except Exception as exc:
            raise ExtractionValidationError(
                "Extracted renter info failed validation"
            ) from exc

    try:
        return RenterInfo(**dict(renter_data))
    except Exception as exc:
        raise ExtractionValidationError(
            "Extracted renter info failed validation"
        ) from exc


def _extract_with_local_heuristics(
    *,
    message_text: str,
    listing_context: str | None,
) -> dict[str, str]:
    normalized = normalize_french_text(message_text)

    name = _first_match(
        message_text,
        (
            r"\bje m[' ]appelle\s+([A-Za-zÀ-ÿ' -]{2,})",
            r"\bmoi c[' ]est\s+([A-Za-zÀ-ÿ' -]{2,})",
        ),
    )
    age_digits = _first_match(
        normalized,
        (r"\b(?:j[' ]?ai|agee? de)\s*(\d{2})\s*ans\b",),
    )
    gender = _extract_gender(normalized)
    work_school = _extract_work_school(normalized)
    guarantor = _extract_guarantor(normalized)
    move_in_date = _extract_move_in_date(normalized)
    rental_duration = _extract_rental_duration(normalized)
    property_listing = _extract_property_listing(normalized, listing_context)

    return {
        "property_listing": property_listing,
        "name": name or "not mentioned",
        "age": age_digits or "not mentioned",
        "gender": gender or "not mentioned",
        "work_school": work_school or "not mentioned",
        "guarantor": guarantor or "not mentioned",
        "move_in_date": move_in_date or "not mentioned",
        "rental_duration": rental_duration or "not mentioned",
    }


def _extract_property_listing(normalized_text: str, listing_context: str | None) -> str:
    if listing_context and listing_context.strip():
        return listing_context.strip()

    for token in ("appartement", "studio", "coloc", "chambre", "t1", "t2", "t3"):
        if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", normalized_text):
            return normalize_rental_term(token, field="property_listing")
    return "not mentioned"


def _extract_age(age_value: str) -> int:
    cleaned = age_value.strip()
    age_match = re.search(r"\b(\d{2})\b", cleaned)
    if age_match is None:
        raise ExtractionValidationError("age is missing or not numeric")
    try:
        return int(age_match.group(1))
    except ValueError as exc:
        raise ExtractionValidationError("age is missing or not numeric") from exc


def _extract_gender(normalized_text: str) -> str | None:
    if re.search(r"\b(femme|feminin|mme|madame|mademoiselle)\b", normalized_text):
        return "femme"
    if re.search(r"\b(homme|masculin|monsieur)\b", normalized_text):
        return "homme"
    return None


def _extract_work_school(normalized_text: str) -> str | None:
    if re.search(
        r"\b(etudiant|etudiante|ecole|universite|fac|stage|alternance)\b",
        normalized_text,
    ):
        return "etudes"
    if re.search(
        r"\b(cdi|cdd|salarie|salariee|travail|emploi|freelance|interim)\b",
        normalized_text,
    ):
        return "emploi"
    return None


def _extract_guarantor(normalized_text: str) -> str | None:
    if "visale" in normalized_text:
        return "visale"
    if re.search(
        r"\b(sans garant|pas de garant|sans caution|pas de caution|aucun garant)\b",
        normalized_text,
    ):
        return "sans_garant"
    if re.search(r"\b(garant|garante|caution)\b", normalized_text):
        return "garant"
    return None


def _extract_move_in_date(normalized_text: str) -> str | None:
    iso_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", normalized_text)
    if iso_match:
        return iso_match.group(1)

    date_match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", normalized_text)
    if date_match:
        day, month, year = (
            int(date_match.group(1)),
            int(date_match.group(2)),
            int(date_match.group(3)),
        )
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _extract_rental_duration(normalized_text: str) -> str | None:
    duration_matches = re.findall(r"\b(\d+)\s*(mois|an|ans)\b", normalized_text)
    if duration_matches:
        number, unit = duration_matches[-1]
        return f"{number} {unit}"
    if "longue duree" in normalized_text or "long terme" in normalized_text:
        return "longue_duree"
    if "courte duree" in normalized_text or "court terme" in normalized_text:
        return "courte_duree"
    return None


def _first_match(value: str, patterns: tuple[str, ...]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, value, flags=re.IGNORECASE)
        if match is None:
            continue
        extracted = " ".join(match.group(1).split()).strip(" ,.;")
        if extracted:
            return extracted
    return None


def _manual_validate_renter_info(renter_info: RenterInfo) -> None:
    required_string_fields = (
        "name",
        "gender",
        "work_school",
        "guarantor",
        "move_in_date",
        "rental_duration",
    )

    for field_name in required_string_fields:
        field_value = getattr(renter_info, field_name, None)
        if not isinstance(field_value, str) or not field_value.strip():
            raise ExtractionValidationError(f"{field_name} must be a non-empty string")

    age = getattr(renter_info, "age", None)
    if not isinstance(age, int) or age < 16 or age > 100:
        raise ExtractionValidationError("age must be an integer between 16 and 100")

    _ensure_date_like(getattr(renter_info, "move_in_date", ""))


def _ensure_date_like(value: str) -> None:
    normalized = value.strip()
    if not normalized:
        raise ExtractionValidationError("move_in_date cannot be empty")

    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    try:
        date.fromisoformat(normalized)
        return
    except ValueError:
        pass

    try:
        datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ExtractionValidationError(
            "move_in_date must be date-like (ISO date or datetime string)"
        ) from exc
