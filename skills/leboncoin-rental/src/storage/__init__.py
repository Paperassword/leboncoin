# pyright: reportMissingImports=false

from .database import DatabaseInitResult, DatabaseManager, init_database
from .embeddings import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_FALLBACK_EMBEDDING_DIMENSION,
    clear_embedding_model_cache,
    generate_embedding,
)
from .fts import KeywordSearchResult, KeywordSearchService, keyword_search
from .repositories import (
    MessageRecord,
    MessageRepository,
    PropertyListingRecord,
    PropertyListingRepository,
)
from .search import SemanticSearchResult, SemanticSearchService, semantic_search
from .vector_store import StoredEmbedding, VectorStore, VectorStoreCapabilities

__all__ = [
    "DatabaseInitResult",
    "DatabaseManager",
    "DEFAULT_EMBEDDING_MODEL",
    "DEFAULT_FALLBACK_EMBEDDING_DIMENSION",
    "clear_embedding_model_cache",
    "generate_embedding",
    "init_database",
    "keyword_search",
    "KeywordSearchResult",
    "KeywordSearchService",
    "MessageRecord",
    "MessageRepository",
    "PropertyListingRecord",
    "PropertyListingRepository",
    "SemanticSearchResult",
    "SemanticSearchService",
    "semantic_search",
    "StoredEmbedding",
    "VectorStore",
    "VectorStoreCapabilities",
]
