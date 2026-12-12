"""SQLite Vector Store & Semantic Retrieval via Ollama `nomic-embed-text:latest`."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from typing import Any

import numpy as np

from ..db.client import get_connection, rows_to_dicts
from ..llm.embedder import EMBED_MODEL, embed_texts_async, embed_texts_sync

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could", "did",
    "do", "does", "for", "from", "get", "give", "got", "had", "has", "have", "he",
    "her", "here", "hey", "hi", "hello", "how", "i", "if", "in", "into", "is", "it",
    "its", "just", "let", "like", "list", "me", "more", "my", "need", "new", "no",
    "not", "now", "of", "on", "or", "our", "out", "please", "pls", "see", "she",
    "should", "show", "so", "some", "tell", "than", "that", "the", "their", "them",
    "then", "there", "these", "they", "this", "to", "us", "was", "we", "were",
    "what", "when", "where", "which", "who", "why", "will", "with", "would", "you",
    "your",
}


def tokenize_query(query: str) -> list[str]:
    raw = re.sub(r"[^a-z0-9_.-]+", " ", query.lower()).split()
    seen: list[str] = []
    for t in raw:
        if len(t) >= 2 and t not in STOP_WORDS and t not in seen:
            seen.append(t)
    return seen


def score_rag_chunk(query: str, chunk: dict[str, Any], tokens: list[str]) -> float:
    if not tokens:
        return 0.0
    text = f"{chunk['doc_key']} {chunk['doc_type']} {chunk['content']}".lower()
    score = 0.0
    for term in tokens:
        if re.search(rf"\b{re.escape(term)}\b", text):
            score += 4.0 if len(term) >= 5 else 2.5
        elif len(term) >= 4 and term in text:
            score += 1.25

    norm_q = query.strip().lower()
    if len(norm_q) >= 6 and norm_q in text:
        score += 6.0
    return score


def _normalize_metadata_json(raw: str | None) -> str:
    try:
        parsed = json.loads(raw or "{}")
        if isinstance(parsed, dict):
            return json.dumps(parsed, separators=(",", ":"), sort_keys=True)
    except Exception:
        pass
    return str(raw or "{}")


def fetch_existing_rag_chunks() -> list[dict[str, Any]]:
    """Fetch existing rag_chunks rows for idempotent diff and upsert."""
    conn = get_connection()
    try:
        return rows_to_dicts(
            conn.execute(
                "SELECT chunk_id, doc_key, doc_type, source_table, chunk_index, "
                "content, content_hash, embedding_model, embedding_json, metadata_json "
                "FROM rag_chunks ORDER BY chunk_id ASC"
            ).fetchall()
        )
    finally:
        conn.close()


def _build_existing_lookup(
    existing_rows: list[dict[str, Any]],
) -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    by_key: dict[tuple[str, int], dict[str, Any]] = {}
    by_doc_key: dict[str, list[dict[str, Any]]] = {}
    for row in existing_rows:
        dk = str(row["doc_key"])
        ci = int(row.get("chunk_index", 0))
        by_key[(dk, ci)] = row
        by_doc_key.setdefault(dk, []).append(row)
    return by_key, by_doc_key


def _match_existing_chunk(
    cand: dict[str, Any],
    cand_counts: dict[str, int],
    by_key: dict[tuple[str, int], dict[str, Any]],
    by_doc_key: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    dk = str(cand["doc_key"])
    ci = int(cand.get("chunk_index", 0))
    exact = by_key.get((dk, ci))
    if exact is not None:
        return exact
    if ci == 0 and cand_counts.get(dk, 0) == 1:
        legacy_matches = by_doc_key.get(dk, [])
        if len(legacy_matches) == 1:
            return legacy_matches[0]
    return None


def diff_rag_chunks(
    candidate_chunks: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare generated chunks against existing rag_chunks without writing anything."""
    by_key, by_doc_key = _build_existing_lookup(existing_rows)
    cand_counts: dict[str, int] = {}
    for cand in candidate_chunks:
        dk = str(cand["doc_key"])
        cand_counts[dk] = cand_counts.get(dk, 0) + 1

    per_doc_type: dict[str, dict[str, int]] = {}

    def _bucket(doc_type: str) -> dict[str, int]:
        if doc_type not in per_doc_type:
            per_doc_type[doc_type] = {
                "add": 0,
                "change": 0,
                "remove": 0,
                "keep": 0,
                "content_changes": 0,
                "metadata_changes": 0,
            }
        return per_doc_type[doc_type]

    matched_existing_ids: set[int] = set()
    for cand in candidate_chunks:
        dt = str(cand["doc_type"])
        bucket = _bucket(dt)
        existing = _match_existing_chunk(cand, cand_counts, by_key, by_doc_key)
        if existing is None:
            bucket["add"] += 1
            continue

        matched_existing_ids.add(int(existing["chunk_id"]))
        existing_hash = existing.get("content_hash") or hashlib.sha256(
            str(existing.get("content") or "").encode("utf-8")
        ).hexdigest()
        same_content = existing_hash == cand["content_hash"]
        same_meta = _normalize_metadata_json(existing.get("metadata_json")) == _normalize_metadata_json(
            cand.get("metadata_json")
        )
        same_scope = existing.get("doc_type") == dt and existing.get("source_table") == cand.get("source_table")
        if same_content and same_meta and same_scope:
            bucket["keep"] += 1
        else:
            bucket["change"] += 1
            if not same_content or not same_scope:
                bucket["content_changes"] += 1
            else:
                bucket["metadata_changes"] += 1

    for existing in existing_rows:
        if int(existing["chunk_id"]) not in matched_existing_ids:
            dt = str(existing.get("doc_type") or "unknown")
            _bucket(dt)["remove"] += 1

    ordered = {dt: per_doc_type[dt] for dt in sorted(per_doc_type)}
    totals = {
        k: sum(bucket[k] for bucket in ordered.values())
        for k in ("add", "change", "remove", "keep", "content_changes", "metadata_changes")
    }
    return {
        "per_doc_type": ordered,
        "totals": totals,
        "candidate_chunks": len(candidate_chunks),
        "existing_chunks": len(existing_rows),
    }


def upsert_rag_chunks(
    chunks: list[dict[str, Any]],
    *,
    force_embed: bool = False,
    batch_size: int = 32,
) -> dict[str, Any]:
    """Idempotently insert new chunks and update changed chunks without deleting existing rows."""
    conn = get_connection()
    try:
        existing_rows = rows_to_dicts(
            conn.execute(
                "SELECT chunk_id, doc_key, doc_type, source_table, chunk_index, "
                "content, content_hash, embedding_model, embedding_json, metadata_json "
                "FROM rag_chunks ORDER BY chunk_id ASC"
            ).fetchall()
        )
        by_key, by_doc_key = _build_existing_lookup(existing_rows)
        cand_counts: dict[str, int] = {}
        for cand in chunks:
            dk = str(cand["doc_key"])
            cand_counts[dk] = cand_counts.get(dk, 0) + 1

        to_embed: list[tuple[dict[str, Any], int | None, str]] = []
        metadata_updates: list[tuple[dict[str, Any], int]] = []
        kept_count = 0
        added_count = 0
        updated_content_count = 0
        updated_metadata_only = 0

        for cand in chunks:
            existing = _match_existing_chunk(cand, cand_counts, by_key, by_doc_key)
            cand_meta = _normalize_metadata_json(cand.get("metadata_json"))
            embed_input = f"[{cand['doc_type']} | {cand['doc_key']}] {cand['content']}"

            if existing is None:
                to_embed.append((cand, None, embed_input))
                added_count += 1
                continue

            chunk_id = int(existing["chunk_id"])
            existing_hash = existing.get("content_hash") or hashlib.sha256(
                str(existing.get("content") or "").encode("utf-8")
            ).hexdigest()
            same_content = existing_hash == cand["content_hash"]
            same_meta = _normalize_metadata_json(existing.get("metadata_json")) == cand_meta
            same_scope = (
                existing.get("doc_type") == cand["doc_type"]
                and existing.get("source_table") == cand["source_table"]
            )
            has_valid_embedding = (
                not force_embed
                and same_content
                and existing.get("embedding_model") == EMBED_MODEL
                and bool(existing.get("embedding_json"))
            )

            if not has_valid_embedding:
                to_embed.append((cand, chunk_id, embed_input))
                updated_content_count += 1
            elif not (same_meta and same_scope):
                metadata_updates.append((cand, chunk_id))
                updated_metadata_only += 1
            else:
                kept_count += 1

        for cand, chunk_id in metadata_updates:
            conn.execute(
                "UPDATE rag_chunks SET doc_type = ?, source_table = ?, chunk_index = ?, metadata_json = ? WHERE chunk_id = ?",
                (
                    cand["doc_type"],
                    cand["source_table"],
                    int(cand.get("chunk_index", 0)),
                    _normalize_metadata_json(cand.get("metadata_json")),
                    chunk_id,
                ),
            )

        embedded_count = 0
        for start in range(0, len(to_embed), batch_size):
            batch = to_embed[start : start + batch_size]
            vecs = embed_texts_sync([item[2] for item in batch])
            for (cand, chunk_id, _), vec in zip(batch, vecs):
                vec_json = json.dumps([round(float(x), 6) for x in vec.tolist()])
                meta_json = _normalize_metadata_json(cand.get("metadata_json"))
                if chunk_id is None:
                    conn.execute(
                        """
                        INSERT INTO rag_chunks
                            (doc_key, doc_type, source_table, chunk_index, content, content_hash, embedding_model, embedding_json, metadata_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cand["doc_key"],
                            cand["doc_type"],
                            cand["source_table"],
                            int(cand.get("chunk_index", 0)),
                            cand["content"],
                            cand["content_hash"],
                            EMBED_MODEL,
                            vec_json,
                            meta_json,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE rag_chunks
                        SET doc_type = ?, source_table = ?, chunk_index = ?, content = ?, content_hash = ?,
                            embedding_model = ?, embedding_json = ?, metadata_json = ?
                        WHERE chunk_id = ?
                        """,
                        (
                            cand["doc_type"],
                            cand["source_table"],
                            int(cand.get("chunk_index", 0)),
                            cand["content"],
                            cand["content_hash"],
                            EMBED_MODEL,
                            vec_json,
                            meta_json,
                            chunk_id,
                        ),
                    )
                embedded_count += 1

        conn.commit()
        return {
            "embed_model": EMBED_MODEL,
            "total_chunks": len(chunks),
            "embedded_now": embedded_count,
            "added": added_count,
            "updated_content": updated_content_count,
            "updated_metadata_only": updated_metadata_only,
            "skipped_unchanged": kept_count + updated_metadata_only,
        }
    finally:
        conn.close()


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
