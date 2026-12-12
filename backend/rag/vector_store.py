"""SQLite Vector Store & Semantic Retrieval via Ollama `nomic-embed-text:latest`."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from typing import Any
from urllib.parse import urlparse

import httpx
import numpy as np

from ..db.client import get_connection, rows_to_dicts
from ..security.pep import score_rag_chunk, tokenize_query

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text:latest")
EMBED_DIM = 768


def is_local_ollama_url(url: str = OLLAMA_URL) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


def _trust_env() -> bool:
    # Bypass HTTP(S)_PROXY environment variables when talking to localhost Ollama
    return not is_local_ollama_url(OLLAMA_URL)


def _normalize(vecs: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


def embed_texts_sync(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.empty((0, EMBED_DIM), dtype=np.float32)
    with httpx.Client(trust_env=_trust_env(), timeout=60.0) as client:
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
    async with httpx.AsyncClient(trust_env=_trust_env(), timeout=20.0) as client:
        resp = await client.post(
            f"{OLLAMA_URL}/api/embed",
            json={"model": EMBED_MODEL, "input": texts, "keep_alive": "15m"},
        )
        resp.raise_for_status()
        arr = np.asarray(resp.json()["embeddings"], dtype=np.float32)
    return _normalize(arr)


def index_rag_chunks(force: bool = False, batch_size: int = 32) -> dict[str, Any]:
    """Compute and persist 768-dim `nomic-embed-text:latest` embeddings for all `rag_chunks`."""
    conn = get_connection()
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT chunk_id, doc_key, doc_type, content, content_hash, embedding_model, embedding_json "
                "FROM rag_chunks ORDER BY chunk_id ASC"
            ).fetchall()
        )
        to_embed: list[tuple[int, str, str]] = []
        for r in rows:
            digest = hashlib.sha256(r["content"].encode("utf-8")).hexdigest()
            already_valid = (
                not force
                and r.get("content_hash") == digest
                and r.get("embedding_model") == EMBED_MODEL
                and bool(r.get("embedding_json"))
            )
            if not already_valid:
                # Include doc_key & doc_type prefix matching copilot-rag- retrieval context
                embed_input = f"[{r['doc_type']} | {r['doc_key']}] {r['content']}"
                to_embed.append((int(r["chunk_id"]), digest, embed_input))

        embedded_count = 0
        for start in range(0, len(to_embed), batch_size):
            batch = to_embed[start : start + batch_size]
            vecs = embed_texts_sync([item[2] for item in batch])
            for (chunk_id, digest, _), vec in zip(batch, vecs):
                vec_json = json.dumps([round(float(x), 6) for x in vec.tolist()])
                conn.execute(
                    "UPDATE rag_chunks SET content_hash = ?, embedding_model = ?, embedding_json = ? WHERE chunk_id = ?",
                    (digest, EMBED_MODEL, vec_json, chunk_id),
                )
                embedded_count += 1
            conn.commit()

        return {
            "embed_model": EMBED_MODEL,
            "total_chunks": len(rows),
            "embedded_now": embedded_count,
            "skipped_unchanged": len(rows) - embedded_count,
        }
    finally:
        conn.close()


async def vector_search(
    query: str,
    *,
    top_k: int = 6,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Retrieve RBAC-scoped chunks using `nomic-embed-text:latest` cosine similarity (+ lexical tie-break)."""
    conn = get_connection()
    try:
        where: list[str] = []
        params: list[Any] = []
        if doc_type:
            where.append("doc_type = ?")
            params.append(doc_type)
        if allowed_doc_types is not None:
            if not allowed_doc_types:
                return [], "none"
            placeholders = ", ".join("?" for _ in allowed_doc_types)
            where.append(f"doc_type IN ({placeholders})")
            params.extend(allowed_doc_types)
        if allowed_schema_relations is not None:
            if allowed_schema_relations:
                rel_ph = ", ".join("?" for _ in allowed_schema_relations)
                where.append(f"(doc_type <> 'schema' OR source_table IN ({rel_ph}))")
                params.extend(allowed_schema_relations)
            else:
                where.append("doc_type <> 'schema'")

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        candidates = rows_to_dicts(
            conn.execute(
                f"SELECT chunk_id, doc_key, doc_type, source_table, chunk_index, content, embedding_model, embedding_json "
                f"FROM rag_chunks {where_sql}",
                params,
            ).fetchall()
        )
    finally:
        conn.close()

    if not candidates:
        return [], EMBED_MODEL

    tokens = tokenize_query(query)
    limit = max(1, min(int(top_k or 6), 12))

    # Try genuine 768-dim cosine vector similarity via nomic-embed-text:latest
    embedded_rows: list[tuple[dict[str, Any], list[float]]] = []
    for ch in candidates:
        raw_emb = ch.get("embedding_json")
        if raw_emb and ch.get("embedding_model") == EMBED_MODEL:
            try:
                vec = json.loads(raw_emb)
                if isinstance(vec, list) and len(vec) > 0:
                    embedded_rows.append((ch, vec))
            except Exception:
                pass

    if embedded_rows:
        try:
            q_vec = (await embed_texts_async([query]))[0]
            mat = np.asarray([vec for _, vec in embedded_rows], dtype=np.float32)
            sims = mat @ q_vec  # already L2-normalized

            ranked: list[dict[str, Any]] = []
            for (ch, _), sim in zip(embedded_rows, sims.tolist()):
                lex_bonus = min(0.08, score_rag_chunk(query, ch, tokens) * 0.01)
                combined = float(sim) + lex_bonus
                ranked.append(
                    {
                        "chunk_id": ch["chunk_id"],
                        "doc_key": ch["doc_key"],
                        "doc_type": ch["doc_type"],
                        "source_table": ch["source_table"],
                        "chunk_index": ch.get("chunk_index", 0),
                        "content": ch["content"],
                        "similarity": round(float(sim), 4),
                        "score": round(combined, 4),
                    }
                )
            ranked.sort(key=lambda x: x["score"], reverse=True)
            return ranked[:limit], EMBED_MODEL
        except Exception:
            pass

    # Fallback: lexical token scoring if Ollama embed service is offline
    scored: list[dict[str, Any]] = []
    for ch in candidates:
        sc = score_rag_chunk(query, ch, tokens)
        if sc > 0:
            scored.append(
                {
                    "chunk_id": ch["chunk_id"],
                    "doc_key": ch["doc_key"],
                    "doc_type": ch["doc_type"],
                    "source_table": ch["source_table"],
                    "chunk_index": ch.get("chunk_index", 0),
                    "content": ch["content"],
                    "similarity": 0.0,
                    "score": sc,
                }
            )
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:limit], "lexical-fallback"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Embed rag_chunks with Ollama nomic-embed-text:latest")
    parser.add_argument("--index", action="store_true", help="Index missing or changed rag_chunks")
    parser.add_argument("--force", action="store_true", help="Re-embed all rag_chunks")
    args = parser.parse_args()
    if args.index or args.force:
        print(json.dumps(index_rag_chunks(force=args.force), indent=2))
    else:
        parser.print_help()
