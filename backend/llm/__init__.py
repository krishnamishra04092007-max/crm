"""Shared Ollama embedding and chat clients for ingestion and query."""
from .chat_client import CHAT_MAX_TOKENS, CHAT_MODEL, CHAT_TIMEOUT_SECONDS, ask_gemma_llm
from .embedder import (
    EMBED_DIM,
    EMBED_MODEL,
    EMBED_USE_PREFIXES,
    OLLAMA_URL,
    embed_texts_async,
    embed_texts_sync,
    format_embed_document,
    format_embed_query,
    is_local_ollama_url,
    trust_env_for_ollama,
)

__all__ = [
    "CHAT_MAX_TOKENS",
    "CHAT_MODEL",
    "CHAT_TIMEOUT_SECONDS",
    "EMBED_DIM",
    "EMBED_MODEL",
    "EMBED_USE_PREFIXES",
    "OLLAMA_URL",
    "ask_gemma_llm",
    "embed_texts_async",
    "embed_texts_sync",
    "format_embed_document",
    "format_embed_query",
    "is_local_ollama_url",
    "trust_env_for_ollama",
]
