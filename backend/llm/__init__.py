"""Shared Ollama embedding and chat clients for ingestion and query."""
from .chat_client import CHAT_MODEL, ask_gemma_llm
from .embedder import (
    EMBED_DIM,
    EMBED_MODEL,
    OLLAMA_URL,
    embed_texts_async,
    embed_texts_sync,
    is_local_ollama_url,
)

__all__ = [
    "CHAT_MODEL",
    "EMBED_DIM",
    "EMBED_MODEL",
    "OLLAMA_URL",
    "ask_gemma_llm",
    "embed_texts_async",
    "embed_texts_sync",
    "is_local_ollama_url",
]
