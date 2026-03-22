from __future__ import annotations

# pyright: reportMissingImports=false

import unittest
from unittest.mock import patch

from src.storage.embeddings import (
    DEFAULT_FALLBACK_EMBEDDING_DIMENSION,
    clear_embedding_model_cache,
    generate_embedding,
)


class EmbeddingGenerationTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_embedding_model_cache()

    def test_generate_embedding_returns_model_vector_shape(self) -> None:
        class FakeSentenceTransformer:
            def __init__(self, model_name: str) -> None:
                self.model_name = model_name

            def encode(self, text: str) -> list[float]:
                self.last_input = text
                return [0.25, -0.5, 1]

        with patch(
            "src.storage.embeddings._import_sentence_transformer_class",
            return_value=FakeSentenceTransformer,
        ):
            embedding = generate_embedding("Bonjour, je cherche une location.")

        self.assertEqual(len(embedding), 3)
        self.assertEqual(embedding, [0.25, -0.5, 1.0])

    def test_generate_embedding_reuses_cached_model_for_same_name(self) -> None:
        init_calls = 0

        class FakeSentenceTransformer:
            def __init__(self, model_name: str) -> None:
                nonlocal init_calls
                init_calls += 1
                self.model_name = model_name

            def encode(self, text: str) -> list[float]:
                return [float(len(text)), 1.0]

        with patch(
            "src.storage.embeddings._import_sentence_transformer_class",
            return_value=FakeSentenceTransformer,
        ):
            first = generate_embedding("message one", model_name="model-a")
            second = generate_embedding("message two", model_name="model-a")
            third = generate_embedding("message three", model_name="model-b")

        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)
        self.assertEqual(len(third), 2)
        self.assertEqual(init_calls, 2)

    def test_generate_embedding_uses_deterministic_fallback_when_unavailable(
        self,
    ) -> None:
        with patch(
            "src.storage.embeddings._import_sentence_transformer_class",
            side_effect=ImportError("sentence_transformers not installed"),
        ):
            first = generate_embedding("Bonjour je suis interesse")
            second = generate_embedding("Bonjour je suis interesse")

        self.assertEqual(len(first), DEFAULT_FALLBACK_EMBEDDING_DIMENSION)
        self.assertEqual(first, second)
        self.assertNotEqual(sum(abs(value) for value in first), 0.0)

    def test_generate_embedding_rejects_empty_text(self) -> None:
        with self.assertRaises(ValueError):
            generate_embedding("   ")


if __name__ == "__main__":
    unittest.main()
