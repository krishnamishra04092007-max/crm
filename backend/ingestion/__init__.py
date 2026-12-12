"""RAG ingestion package (loader, chunker, pipeline)."""
from .chunker import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, chunk_documents, chunk_text, compute_content_hash
from .loader import extract_corpus_documents

__all__ = [
    "DEFAULT_CHUNK_OVERLAP",
    "DEFAULT_CHUNK_SIZE",
    "chunk_documents",
    "chunk_text",
    "compute_content_hash",
    "extract_corpus_documents",
]
