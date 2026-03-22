from __future__ import annotations

# pyright: reportMissingImports=false

import hashlib
import math
from functools import lru_cache
from typing import Any


DEFAULT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_FALLBACK_EMBEDDING_DIMENSION = 384


def _import_sentence_transformer_class() -> Any:
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer


@lru_cache(maxsize=None)
def _load_sentence_transformer_model(model_name: str) -> Any:
    sentence_transformer_class = _import_sentence_transformer_class()
    return sentence_transformer_class(model_name)


def clear_embedding_model_cache() -> None:
    _load_sentence_transformer_model.cache_clear()


def generate_embedding(
    text: str,
    *,
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    fallback_dimension: int = DEFAULT_FALLBACK_EMBEDDING_DIMENSION,
    allow_fallback: bool = True,
) -> list[float]:
    message_text = (text or "").strip()
    if not message_text:
        raise ValueError("text must not be empty")

    if fallback_dimension <= 0:
        raise ValueError("fallback_dimension must be a positive integer")

    try:
        model = _load_sentence_transformer_model(model_name)
        return _coerce_vector(model.encode(message_text))
    except Exception:
        if not allow_fallback:
            raise
        return _generate_deterministic_fallback_embedding(
            message_text,
            dimension=fallback_dimension,
        )


def _coerce_vector(raw_vector: Any) -> list[float]:
    if hasattr(raw_vector, "tolist"):
        raw_vector = raw_vector.tolist()

    if isinstance(raw_vector, tuple):
        raw_vector = list(raw_vector)

    if isinstance(raw_vector, list) and raw_vector:
        first = raw_vector[0]
        if isinstance(first, tuple):
            raw_vector = list(first)
        elif isinstance(first, list):
            raw_vector = first

    if not isinstance(raw_vector, list) or not raw_vector:
        raise TypeError("embedding output must be a non-empty vector")

    return [float(value) for value in raw_vector]


def _generate_deterministic_fallback_embedding(
    text: str, *, dimension: int
) -> list[float]:
    normalized_text = " ".join(text.lower().split())
    if not normalized_text:
        return [0.0] * dimension

    vector = [0.0] * dimension
    for token in normalized_text.split(" "):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], byteorder="big", signed=False) % dimension
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        magnitude = 0.5 + (digest[5] / 255.0)
        vector[index] += sign * magnitude

    norm = math.sqrt(sum(component * component for component in vector))
    if norm == 0.0:
        return vector

    return [component / norm for component in vector]
