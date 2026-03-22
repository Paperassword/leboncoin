from __future__ import annotations

import re
import unicodedata

FRENCH_RENTAL_TERM_SYNONYMS: dict[str, dict[str, tuple[str, ...]]] = {
    "property_listing": {
        "appartement": ("appartement", "appart"),
        "studio": ("studio", "t1"),
        "deux_pieces": ("t2", "f2", "2 pieces", "deux pieces"),
        "colocation": ("coloc", "colocation"),
        "chambre": ("chambre",),
    },
    "gender": {
        "homme": ("homme", "masculin", "monsieur", "m"),
        "femme": ("femme", "feminin", "féminin", "madame", "mme"),
    },
    "work_school": {
        "emploi": (
            "emploi",
            "travail",
            "job",
            "poste",
            "situation professionnelle",
            "activite professionnelle",
            "activité professionnelle",
        ),
        "salarie": ("salarie", "salarié", "employe", "employé", "en poste"),
        "etudes": (
            "etude",
            "étude",
            "etudes",
            "études",
            "ecole",
            "école",
            "universite",
            "université",
            "fac",
            "faculte",
            "faculté",
            "formation",
            "alternance",
            "apprentissage",
            "stage",
            "etudiant",
            "étudiant",
            "etudiante",
            "étudiante",
        ),
    },
    "guarantor": {
        "garant": (
            "garant",
            "garante",
            "caution",
            "garant physique",
            "caution solidaire",
            "personne caution",
        ),
        "visale": ("visale", "garantie visale"),
        "sans_garant": (
            "pas de garant",
            "sans garant",
            "aucun garant",
            "pas de caution",
            "sans caution",
        ),
    },
    "move_in_date": {
        "immediat": (
            "des maintenant",
            "dès maintenant",
            "immediatement",
            "immédiatement",
            "tout de suite",
            "a partir de maintenant",
            "à partir de maintenant",
            "des que possible",
            "dès que possible",
        ),
    },
    "rental_duration": {
        "longue_duree": (
            "longue duree",
            "longue durée",
            "long terme",
            "bail long",
            "12 mois",
            "1 an",
        ),
        "courte_duree": (
            "courte duree",
            "courte durée",
            "court terme",
            "bail court",
            "temporaire",
            "6 mois",
        ),
    },
}

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_french_text(value: str) -> str:
    lowered = value.casefold()
    decomposed = unicodedata.normalize("NFKD", lowered)
    without_accents = "".join(
        char for char in decomposed if unicodedata.category(char) != "Mn"
    )
    compacted = _WHITESPACE_RE.sub(" ", without_accents)
    return compacted.strip()


def _build_term_lookup() -> dict[str, dict[str, str]]:
    lookup: dict[str, dict[str, str]] = {}

    for field_name, canonical_map in FRENCH_RENTAL_TERM_SYNONYMS.items():
        field_lookup: dict[str, str] = {}
        for canonical_term, synonyms in canonical_map.items():
            for synonym in synonyms:
                field_lookup[normalize_french_text(synonym)] = canonical_term
        lookup[field_name] = field_lookup

    return lookup


FRENCH_RENTAL_TERM_LOOKUP = _build_term_lookup()


def normalize_rental_term(term: str, *, field: str | None = None) -> str:
    normalized_input = normalize_french_text(term)
    if not normalized_input:
        return ""

    if field is not None:
        field_lookup = FRENCH_RENTAL_TERM_LOOKUP.get(field)
        if field_lookup is None:
            return term.strip()
        return field_lookup.get(normalized_input, term.strip())

    for field_lookup in FRENCH_RENTAL_TERM_LOOKUP.values():
        canonical_term = field_lookup.get(normalized_input)
        if canonical_term is not None:
            return canonical_term

    return term.strip()


def is_known_rental_term(term: str, *, field: str | None = None) -> bool:
    normalized_input = normalize_french_text(term)
    if not normalized_input:
        return False

    if field is not None:
        field_lookup = FRENCH_RENTAL_TERM_LOOKUP.get(field)
        if field_lookup is None:
            return False
        return normalized_input in field_lookup

    for field_lookup in FRENCH_RENTAL_TERM_LOOKUP.values():
        if normalized_input in field_lookup:
            return True

    return False
