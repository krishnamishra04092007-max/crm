"""Shared Ollama embedding client (`nomic-embed-text:latest`)."""
from __future__ import annotations

import os
from urllib.parse import urlparse

import httpx
import numpy as np

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text:latest")
EMBED_DIM = 768
EMBED_USE_PREFIXES = os.getenv("EMBED_USE_PREFIXES", "true").strip().lower() not in {"0", "false", "no", "off"}


def format_embed_document(text: str) -> str:
    return f"search_document: {text}" if EMBED_USE_PREFIXES else text


def format_embed_query(text: str) -> str:
    return f"search_query: {text}" if EMBED_USE_PREFIXES else text


def is_local_ollama_url(url: str = OLLAMA_URL) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


def trust_env_for_ollama(url: str = OLLAMA_URL) -> bool:
    # Bypass HTTP(S)_PROXY environment variables when talking to localhost Ollama
    return not is_local_ollama_url(url)


def _normalize(vecs: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


def embed_texts_sync(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.empty((0, EMBED_DIM), dtype=np.float32)
    with httpx.Client(trust_env=trust_env_for_ollama(OLLAMA_URL), timeout=60.0) as client:
        resp = client.post(
            f"{OLLAMA_URL}/api/embed",
            json={"model": EMBED_MODEL, "input": texts, "keep_alive": "15m"},
        )
        resp.raise_for_status()
        arr = np.asarray(resp.json()["embeddings"], dtype=np.float32)
    return _normalize(arr)


async def embed_texts_async(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.empty((0, EMBED_DIM), dtype=np.float32)
    async with httpx.AsyncClient(trust_env=trust_env_for_ollama(OLLAMA_URL), timeout=20.0) as client:
        resp = await client.post(
            f"{OLLAMA_URL}/api/embed",
            json={"model": EMBED_MODEL, "input": texts, "keep_alive": "15m"},
        )
        resp.raise_for_status()
        arr = np.asarray(resp.json()["embeddings"], dtype=np.float32)
    return _normalize(arr)
