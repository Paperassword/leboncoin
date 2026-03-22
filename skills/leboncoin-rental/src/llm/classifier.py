from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class MessageClassification:
    is_rental_related: bool
    rental_signal_count: int
    non_rental_signal_count: int
    matched_rental_signals: tuple[str, ...]
    matched_non_rental_signals: tuple[str, ...]


_RENTAL_SIGNALS: tuple[str, ...] = (
    "appartement",
    "studio",
    "logement",
    "location",
    "locataire",
    "louer",
    "bail",
    "loyer",
    "charges",
    "garant",
    "visale",
    "caution",
    "dossier",
    "quittance",
    "proprietaire",
    "agence",
    "colocation",
    "coloc",
    "chambre",
    "emmenag",
    "entree dans les lieux",
    "disponible a partir",
    "date d entree",
)

_RENTAL_LISTING_TOKENS: tuple[str, ...] = (
    "t1",
    "t2",
    "t3",
    "t4",
    "f1",
    "f2",
    "f3",
    "f4",
)

_RENTAL_PHRASES: tuple[str, ...] = (
    "votre appartement",
    "votre studio",
    "toujours disponible",
    "est il toujours disponible",
    "est ce toujours disponible",
    "interesse par la location",
    "interessee par la location",
    "candidature location",
    "dossier locataire",
)

_NON_RENTAL_SIGNALS: tuple[str, ...] = (
    "mondial relay",
    "point relais",
    "envoi possible",
    "expedition",
    "livraison",
    "colis",
    "vinted",
    "paypal",
    "crypto",
    "echange",
    "reprise",
    "garantie constructeur",
    "kilometrage",
    "carte grise",
)


def classify_message_relevance(message_text: str | None) -> MessageClassification:
    normalized = _normalize(message_text)
    if not normalized:
        return MessageClassification(
            is_rental_related=False,
            rental_signal_count=0,
            non_rental_signal_count=0,
            matched_rental_signals=(),
            matched_non_rental_signals=(),
        )

    matched_rental_signals = _collect_matches(
        normalized,
        _RENTAL_SIGNALS + _RENTAL_PHRASES,
    )
    matched_non_rental_signals = _collect_matches(normalized, _NON_RENTAL_SIGNALS)

    listing_signal_count = sum(
        1
        for token in _RENTAL_LISTING_TOKENS
        if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", normalized)
    )

    rental_signal_count = len(matched_rental_signals) + listing_signal_count
    non_rental_signal_count = len(matched_non_rental_signals)

    if rental_signal_count == 0:
        is_rental_related = False
    elif rental_signal_count >= 2 and non_rental_signal_count == 0:
        is_rental_related = True
    elif rental_signal_count >= 3 and non_rental_signal_count <= 1:
        is_rental_related = True
    else:
        is_rental_related = False

    return MessageClassification(
        is_rental_related=is_rental_related,
        rental_signal_count=rental_signal_count,
        non_rental_signal_count=non_rental_signal_count,
        matched_rental_signals=matched_rental_signals,
        matched_non_rental_signals=matched_non_rental_signals,
    )


def is_rental_related_message(message_text: str | None) -> bool:
    return classify_message_relevance(message_text).is_rental_related


def _collect_matches(text: str, signals: tuple[str, ...]) -> tuple[str, ...]:
    matches = tuple(dict.fromkeys(signal for signal in signals if signal in text))
    return matches


def _normalize(value: str | None) -> str:
    lowered = (value or "").lower().strip()
    if not lowered:
        return ""

    ascii_value = "".join(
        char
        for char in unicodedata.normalize("NFKD", lowered)
        if not unicodedata.combining(char)
    )
    return " ".join(ascii_value.split())
