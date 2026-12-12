"""Deterministic text chunking and SHA-256 content_hash builder (ported from v1 rag.py)."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

DEFAULT_CHUNK_SIZE = 750
DEFAULT_CHUNK_OVERLAP = 100


def compute_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def chunk_text(
    text: str,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text into deterministic overlapping chunks preserving sentence/word boundaries."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size.")

    cleaned = re.sub(r"[ \t]+", " ", (text or "").strip())
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total = len(cleaned)
    while start < total:
        end = min(total, start + chunk_size)
        if end < total:
            min_cut = start + max(1, chunk_size // 2)
            split_at = -1
            for sep in ("\n\n", ". ", "! ", "? ", "\n", "; ", " "):
                pos = cleaned.rfind(sep, min_cut, end)
                if pos > split_at:
                    split_at = pos + (0 if sep.isspace() else len(sep.rstrip()))
            if split_at > start:
                end = split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total:
            break
        next_start = max(start + 1, end - overlap)
        while next_start < total and cleaned[next_start].isspace():
            next_start += 1
        start = next_start

    return chunks


def chunk_documents(
    documents: list[dict[str, Any]],
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[dict[str, Any]]:
    """Chunk authorized, access-tagged documents into rag_chunks rows."""
    chunk_rows: list[dict[str, Any]] = []
    for doc in documents:
        parts = chunk_text(str(doc.get("content") or ""), chunk_size=chunk_size, overlap=overlap)
        meta = dict(doc.get("metadata") or {})
        meta_json = json.dumps(meta, separators=(",", ":"), sort_keys=True)
        for idx, piece in enumerate(parts):
            chunk_rows.append(
                {
                    "doc_key": doc["doc_key"],
                    "doc_type": doc["doc_type"],
                    "source_table": doc["source_table"],
                    "chunk_index": idx,
                    "content": piece,
                    "content_hash": compute_content_hash(piece),
                    "metadata_json": meta_json,
                }
            )
    return chunk_rows
