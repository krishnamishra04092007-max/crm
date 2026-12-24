"""SQLite Vector Store, FTS5 Keyword Index, Embedding Cache, and Hybrid RRF Retrieval."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

import numpy as np

from ..db.client import get_connection, get_db_path, rows_to_dicts
from ..llm import embedder
from ..llm.embedder import embed_texts_async, embed_texts_sync
from ..query.cache import QUESTION_EMBED_CACHE, normalize_question

logger = logging.getLogger(__name__)

_INDEX_LOCK = threading.Lock()
_INDEXED_PATHS: set[Path] = set()
_FTS5_AVAILABLE: dict[Path, bool] = {}

_CACHE_LOCK = threading.Lock()
_EMB_CACHE: dict[str, Any] = {}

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


def _current_embed_config_sig() -> str:
    return f"{embedder.EMBED_MODEL}|prefixes={int(embedder.EMBED_USE_PREFIXES)}"


def _read_index_version(conn: sqlite3.Connection) -> str:
    try:
        row = conn.execute("SELECT value FROM rag_meta WHERE key = 'index_version'").fetchone()
        return str(row["value"]) if row and row["value"] is not None else "0"
    except sqlite3.OperationalError:
        return "0"


def get_rag_index_version() -> str:
    """Return the current rag_meta.index_version from the active database."""
    conn = get_connection()
    try:
        return _read_index_version(conn)
    finally:
        conn.close()


def _bump_index_version(conn: sqlite3.Connection) -> str:
    cur = _read_index_version(conn)
    try:
        next_ver = str(int(cur) + 1)
    except ValueError:
        next_ver = "1"
    conn.execute(
        "INSERT INTO rag_meta (key, value) VALUES ('index_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (next_ver,),
    )
    conn.execute(
        "INSERT INTO rag_meta (key, value) VALUES ('embed_config_sig', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_current_embed_config_sig(),),
    )
    return next_ver


def clear_embedding_cache() -> None:
    with _CACHE_LOCK:
        _EMB_CACHE.clear()


def get_tenant_id() -> str:
    """Return the active tenant_id from TENANT_ID (default 'default')."""
    val = os.getenv("TENANT_ID", "default").strip()
    return val or "default"


def ensure_rag_indexes(conn: sqlite3.Connection | None = None) -> bool:
    """Idempotently create rag_chunks SQL indexes, rag_meta, and FTS5 table + triggers."""
    own_conn = conn is None
    active_path = get_db_path().resolve()
    if own_conn:
        conn = get_connection()
    try:
        with _INDEX_LOCK:
            conn.execute("CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_type ON rag_chunks(doc_type)")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_type_source ON rag_chunks(doc_type, source_table)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_key_chunk_index ON rag_chunks(doc_key, chunk_index)"
            )

            existing_cols = {
                str(r["name"]) for r in conn.execute("PRAGMA table_info(rag_chunks)").fetchall()
            }
            if "tenant_id" not in existing_cols:
                conn.execute("ALTER TABLE rag_chunks ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
            if "acl_roles" not in existing_cols:
                conn.execute("ALTER TABLE rag_chunks ADD COLUMN acl_roles TEXT NOT NULL DEFAULT ''")
            if "owner_operator_id" not in existing_cols:
                conn.execute("ALTER TABLE rag_chunks ADD COLUMN owner_operator_id TEXT NOT NULL DEFAULT ''")

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunks_tenant_doc_type ON rag_chunks(tenant_id, doc_type)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS uploaded_documents (
                    doc_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL DEFAULT 'default',
                    owner_operator_id TEXT NOT NULL DEFAULT '',
                    owner_role TEXT NOT NULL DEFAULT '',
                    filename TEXT NOT NULL DEFAULT '',
                    sha256 TEXT NOT NULL DEFAULT '',
                    byte_size INTEGER NOT NULL DEFAULT 0,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'queued',
                    error TEXT NOT NULL DEFAULT '',
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    acl_roles TEXT NOT NULL DEFAULT '',
                    uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                    UNIQUE(tenant_id, owner_operator_id, sha256)
                )
                """
            )
            conn.execute("CREATE TABLE IF NOT EXISTS rag_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '')")

            ver_row = conn.execute("SELECT value FROM rag_meta WHERE key = 'index_version'").fetchone()
            sig_row = conn.execute("SELECT value FROM rag_meta WHERE key = 'embed_config_sig'").fetchone()
            cur_sig = _current_embed_config_sig()
            if ver_row is None:
                conn.execute("INSERT OR IGNORE INTO rag_meta (key, value) VALUES ('index_version', '1')")
                conn.execute(
                    "INSERT INTO rag_meta (key, value) VALUES ('embed_config_sig', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (cur_sig,),
                )
            elif sig_row is None or str(sig_row["value"]) != cur_sig:
                _bump_index_version(conn)

            fts_ok = False
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS rag_chunks_fts USING fts5(
                        content,
                        doc_key,
                        content='rag_chunks',
                        content_rowid='chunk_id'
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS rag_chunks_ai AFTER INSERT ON rag_chunks BEGIN
                        INSERT INTO rag_chunks_fts(rowid, content, doc_key)
                        VALUES (new.chunk_id, new.content, new.doc_key);
                    END
                    """
                )
                conn.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS rag_chunks_ad AFTER DELETE ON rag_chunks BEGIN
                        INSERT INTO rag_chunks_fts(rag_chunks_fts, rowid, content, doc_key)
                        VALUES ('delete', old.chunk_id, old.content, old.doc_key);
                    END
                    """
                )
                conn.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS rag_chunks_au AFTER UPDATE ON rag_chunks BEGIN
                        INSERT INTO rag_chunks_fts(rag_chunks_fts, rowid, content, doc_key)
                        VALUES ('delete', old.chunk_id, old.content, old.doc_key);
                        INSERT INTO rag_chunks_fts(rowid, content, doc_key)
                        VALUES (new.chunk_id, new.content, new.doc_key);
                    END
                    """
                )
                chunk_cnt = int(conn.execute("SELECT COUNT(*) FROM rag_chunks").fetchone()[0])
                fts_cnt = int(conn.execute("SELECT COUNT(*) FROM rag_chunks_fts_docsize").fetchone()[0])
                if chunk_cnt > 0 and fts_cnt == 0:
                    conn.execute("INSERT INTO rag_chunks_fts(rag_chunks_fts) VALUES('rebuild')")
                fts_ok = True
            except sqlite3.OperationalError as exc:
                logger.warning("SQLite FTS5 unavailable; falling back to Python lexical scoring: %r", exc)
                fts_ok = False

            conn.commit()
            _FTS5_AVAILABLE[active_path] = fts_ok
            _INDEXED_PATHS.add(active_path)
            return fts_ok
    finally:
        if own_conn and conn is not None:
            conn.close()


def _ensure_ready(conn: sqlite3.Connection) -> bool:
    active_path = get_db_path().resolve()
    if active_path not in _INDEXED_PATHS:
        return ensure_rag_indexes(conn)
    # Also detect embed config changes (e.g. EMBED_USE_PREFIXES toggled in env/tests)
    sig_row = conn.execute("SELECT value FROM rag_meta WHERE key = 'embed_config_sig'").fetchone()
    if sig_row is None or str(sig_row["value"]) != _current_embed_config_sig():
        with _INDEX_LOCK:
            _bump_index_version(conn)
            conn.commit()
    return _FTS5_AVAILABLE.get(active_path, True)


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
        ensure_rag_indexes(conn)
        existing_rows = rows_to_dicts(
            conn.execute(
                "SELECT chunk_id, doc_key, doc_type, source_table, chunk_index, "
                "content, content_hash, embedding_model, embedding_json, metadata_json, "
                "tenant_id, acl_roles, owner_operator_id "
                "FROM rag_chunks ORDER BY chunk_id ASC"
            ).fetchall()
        )
        by_key, by_doc_key = _build_existing_lookup(existing_rows)
        reusable_by_tenant_hash: dict[tuple[str, str], str] = {}
        for er in existing_rows:
            if (
                er.get("embedding_model") == embedder.EMBED_MODEL
                and er.get("embedding_json")
                and er.get("content_hash")
            ):
                t_id = str(er.get("tenant_id") or "default")
                reusable_by_tenant_hash.setdefault((t_id, str(er["content_hash"])), str(er["embedding_json"]))

        cand_counts: dict[str, int] = {}
        for cand in chunks:
            dk = str(cand["doc_key"])
            cand_counts[dk] = cand_counts.get(dk, 0) + 1

        to_embed: list[tuple[dict[str, Any], int | None, str]] = []
        reused_inserts: list[tuple[dict[str, Any], int | None, str]] = []
        metadata_updates: list[tuple[dict[str, Any], int]] = []
        kept_count = 0
        added_count = 0
        updated_content_count = 0
        updated_metadata_only = 0

        for cand in chunks:
            existing = _match_existing_chunk(cand, cand_counts, by_key, by_doc_key)
            cand_meta = _normalize_metadata_json(cand.get("metadata_json"))
            cand_tenant = str(cand.get("tenant_id") or "default")
            cand_acl = str(cand.get("acl_roles") or "")
            cand_owner = str(cand.get("owner_operator_id") or "")
            raw_doc_text = f"[{cand['doc_type']} | {cand['doc_key']}] {cand['content']}"
            embed_input = embedder.format_embed_document(raw_doc_text)

            if existing is None:
                reused_vec = None if force_embed else reusable_by_tenant_hash.get((cand_tenant, str(cand["content_hash"])))
                if reused_vec:
                    reused_inserts.append((cand, None, reused_vec))
                else:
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
                and str(existing.get("tenant_id") or "default") == cand_tenant
                and str(existing.get("acl_roles") or "") == cand_acl
                and str(existing.get("owner_operator_id") or "") == cand_owner
            )
            has_valid_embedding = (
                not force_embed
                and same_content
                and existing.get("embedding_model") == embedder.EMBED_MODEL
                and bool(existing.get("embedding_json"))
            )

            if not has_valid_embedding:
                reused_vec = None if force_embed else reusable_by_tenant_hash.get((cand_tenant, str(cand["content_hash"])))
                if reused_vec:
                    reused_inserts.append((cand, chunk_id, reused_vec))
                else:
                    to_embed.append((cand, chunk_id, embed_input))
                updated_content_count += 1
            elif not (same_meta and same_scope):
                metadata_updates.append((cand, chunk_id))
                updated_metadata_only += 1
            else:
                kept_count += 1

        for cand, chunk_id in metadata_updates:
            conn.execute(
                "UPDATE rag_chunks SET doc_type = ?, source_table = ?, chunk_index = ?, metadata_json = ?, "
                "tenant_id = ?, acl_roles = ?, owner_operator_id = ? WHERE chunk_id = ?",
                (
                    cand["doc_type"],
                    cand["source_table"],
                    int(cand.get("chunk_index", 0)),
                    _normalize_metadata_json(cand.get("metadata_json")),
                    str(cand.get("tenant_id") or "default"),
                    str(cand.get("acl_roles") or ""),
                    str(cand.get("owner_operator_id") or ""),
                    chunk_id,
                ),
            )

        for cand, chunk_id, vec_json in reused_inserts:
            meta_json = _normalize_metadata_json(cand.get("metadata_json"))
            cand_tenant = str(cand.get("tenant_id") or "default")
            cand_acl = str(cand.get("acl_roles") or "")
            cand_owner = str(cand.get("owner_operator_id") or "")
            if chunk_id is None:
                conn.execute(
                    """
                    INSERT INTO rag_chunks
                        (doc_key, doc_type, source_table, chunk_index, content, content_hash,
                         embedding_model, embedding_json, metadata_json, tenant_id, acl_roles, owner_operator_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cand["doc_key"],
                        cand["doc_type"],
                        cand["source_table"],
                        int(cand.get("chunk_index", 0)),
                        cand["content"],
                        cand["content_hash"],
                        embedder.EMBED_MODEL,
                        vec_json,
                        meta_json,
                        cand_tenant,
                        cand_acl,
                        cand_owner,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE rag_chunks
                    SET doc_type = ?, source_table = ?, chunk_index = ?, content = ?, content_hash = ?,
                        embedding_model = ?, embedding_json = ?, metadata_json = ?,
                        tenant_id = ?, acl_roles = ?, owner_operator_id = ?
                    WHERE chunk_id = ?
                    """,
                    (
                        cand["doc_type"],
                        cand["source_table"],
                        int(cand.get("chunk_index", 0)),
                        cand["content"],
                        cand["content_hash"],
                        embedder.EMBED_MODEL,
                        vec_json,
                        meta_json,
                        cand_tenant,
                        cand_acl,
                        cand_owner,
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
                cand_tenant = str(cand.get("tenant_id") or "default")
                cand_acl = str(cand.get("acl_roles") or "")
                cand_owner = str(cand.get("owner_operator_id") or "")
                if chunk_id is None:
                    conn.execute(
                        """
                        INSERT INTO rag_chunks
                            (doc_key, doc_type, source_table, chunk_index, content, content_hash,
                             embedding_model, embedding_json, metadata_json, tenant_id, acl_roles, owner_operator_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cand["doc_key"],
                            cand["doc_type"],
                            cand["source_table"],
                            int(cand.get("chunk_index", 0)),
                            cand["content"],
                            cand["content_hash"],
                            embedder.EMBED_MODEL,
                            vec_json,
                            meta_json,
                            cand_tenant,
                            cand_acl,
                            cand_owner,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE rag_chunks
                        SET doc_type = ?, source_table = ?, chunk_index = ?, content = ?, content_hash = ?,
                            embedding_model = ?, embedding_json = ?, metadata_json = ?,
                            tenant_id = ?, acl_roles = ?, owner_operator_id = ?
                        WHERE chunk_id = ?
                        """,
                        (
                            cand["doc_type"],
                            cand["source_table"],
                            int(cand.get("chunk_index", 0)),
                            cand["content"],
                            cand["content_hash"],
                            embedder.EMBED_MODEL,
                            vec_json,
                            meta_json,
                            cand_tenant,
                            cand_acl,
                            cand_owner,
                            chunk_id,
                        ),
                    )
                embedded_count += 1

        if metadata_updates or embedded_count > 0:
            _bump_index_version(conn)
        conn.commit()
        return {
            "embed_model": embedder.EMBED_MODEL,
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
    """Compute and persist 768-dim embeddings for all `rag_chunks`."""
    conn = get_connection()
    try:
        ensure_rag_indexes(conn)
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
                and r.get("embedding_model") == embedder.EMBED_MODEL
                and bool(r.get("embedding_json"))
            )
            if not already_valid:
                raw_doc_text = f"[{r['doc_type']} | {r['doc_key']}] {r['content']}"
                embed_input = embedder.format_embed_document(raw_doc_text)
                to_embed.append((int(r["chunk_id"]), digest, embed_input))

        embedded_count = 0
        for start in range(0, len(to_embed), batch_size):
            batch = to_embed[start : start + batch_size]
            vecs = embed_texts_sync([item[2] for item in batch])
            for (chunk_id, digest, _), vec in zip(batch, vecs):
                vec_json = json.dumps([round(float(x), 6) for x in vec.tolist()])
                conn.execute(
                    "UPDATE rag_chunks SET content_hash = ?, embedding_model = ?, embedding_json = ? WHERE chunk_id = ?",
                    (digest, embedder.EMBED_MODEL, vec_json, chunk_id),
                )
                embedded_count += 1
            conn.commit()

        if embedded_count > 0:
            _bump_index_version(conn)
            conn.commit()

        return {
            "embed_model": embedder.EMBED_MODEL,
            "total_chunks": len(rows),
            "embedded_now": embedded_count,
            "skipped_unchanged": len(rows) - embedded_count,
        }
    finally:
        conn.close()


def _build_role_where_sql(
    *,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
    operator_id: str | None = None,
    tenant_id: str | None = None,
    table_alias: str = "",
) -> tuple[str, list[Any], bool]:
    """Build SQL WHERE clause matching the exact PDP role + tenant + ACL filter. Returns (where_sql, params, empty_scope)."""
    prefix = f"{table_alias}." if table_alias else ""
    where: list[str] = []
    params: list[Any] = []
    effective_tenant = (tenant_id if tenant_id is not None else get_tenant_id()).strip() or "default"
    where.append(f"{prefix}tenant_id = ?")
    params.append(effective_tenant)

    if doc_type:
        where.append(f"{prefix}doc_type = ?")
        params.append(doc_type)
    if allowed_doc_types is not None:
        if not allowed_doc_types:
            return "", [], True
        placeholders = ", ".join("?" for _ in allowed_doc_types)
        where.append(f"{prefix}doc_type IN ({placeholders})")
        params.extend(allowed_doc_types)
    if allowed_schema_relations is not None:
        if allowed_schema_relations:
            rel_ph = ", ".join("?" for _ in allowed_schema_relations)
            where.append(f"({prefix}doc_type <> 'schema' OR {prefix}source_table IN ({rel_ph}))")
            params.extend(allowed_schema_relations)
        else:
            where.append(f"{prefix}doc_type <> 'schema'")

    norm_role = (role or "").strip().lower()
    norm_op = (operator_id or "").strip()
    acl_parts = [f"COALESCE({prefix}acl_roles, '') = ''"]
    if norm_role:
        acl_parts.append(f"instr(',' || lower({prefix}acl_roles) || ',', ?) > 0")
        params.append(f",{norm_role},")
    if norm_op:
        acl_parts.append(f"{prefix}owner_operator_id = ?")
        params.append(norm_op)
    where.append("(" + " OR ".join(acl_parts) + ")")

    where_sql = " AND ".join(where)
    return where_sql, params, False


def _build_role_mask(
    doc_types: np.ndarray,
    source_tables: np.ndarray,
    *,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    tenant_ids: np.ndarray | None = None,
    acl_roles_arr: np.ndarray | None = None,
    owner_operator_ids: np.ndarray | None = None,
    role: str | None = None,
    operator_id: str | None = None,
    tenant_id: str | None = None,
) -> np.ndarray:
    """Boolean mask on cached arrays matching _build_role_where_sql identically."""
    n = len(doc_types)
    if n == 0:
        return np.zeros(0, dtype=bool)
    mask = np.ones(n, dtype=bool)
    effective_tenant = (tenant_id if tenant_id is not None else get_tenant_id()).strip() or "default"
    if tenant_ids is not None:
        mask &= tenant_ids == effective_tenant
    if doc_type:
        mask &= doc_types == doc_type
    if allowed_doc_types is not None:
        if not allowed_doc_types:
            return np.zeros(n, dtype=bool)
        mask &= np.isin(doc_types, list(allowed_doc_types))
    if allowed_schema_relations is not None:
        if allowed_schema_relations:
            mask &= (doc_types != "schema") | np.isin(source_tables, list(allowed_schema_relations))
        else:
            mask &= doc_types != "schema"

    if acl_roles_arr is not None:
        norm_role = (role or "").strip().lower()
        norm_op = (operator_id or "").strip()
        acl_mask = acl_roles_arr == ""
        if norm_role:
            role_match = np.asarray(
                [norm_role in {r.strip().lower() for r in str(a).split(",") if r.strip()} for a in acl_roles_arr],
                dtype=bool,
            )
            acl_mask |= role_match
        if norm_op and owner_operator_ids is not None:
            acl_mask |= owner_operator_ids == norm_op
        mask &= acl_mask

    return mask


def _get_cached_embeddings(conn: sqlite3.Connection) -> dict[str, Any]:
    active_path = str(get_db_path().resolve())
    index_version = _read_index_version(conn)
    model_name = embedder.EMBED_MODEL
    use_prefixes = embedder.EMBED_USE_PREFIXES

    with _CACHE_LOCK:
        if (
            _EMB_CACHE.get("db_path") == active_path
            and _EMB_CACHE.get("index_version") == index_version
            and _EMB_CACHE.get("embed_model") == model_name
            and _EMB_CACHE.get("use_prefixes") == use_prefixes
        ):
            return _EMB_CACHE

    rows = rows_to_dicts(
        conn.execute(
            "SELECT chunk_id, doc_type, source_table, tenant_id, acl_roles, owner_operator_id, embedding_json "
            "FROM rag_chunks WHERE embedding_model = ? AND embedding_json <> '' ORDER BY chunk_id ASC",
            (model_name,),
        ).fetchall()
    )

    chunk_ids: list[int] = []
    doc_types: list[str] = []
    source_tables: list[str] = []
    tenant_ids: list[str] = []
    acl_roles_list: list[str] = []
    owner_operator_ids: list[str] = []
    vecs: list[list[float]] = []

    for r in rows:
        try:
            vec = json.loads(r["embedding_json"])
            if isinstance(vec, list) and len(vec) > 0:
                chunk_ids.append(int(r["chunk_id"]))
                doc_types.append(str(r["doc_type"]))
                source_tables.append(str(r["source_table"]))
                tenant_ids.append(str(r.get("tenant_id") or "default"))
                acl_roles_list.append(str(r.get("acl_roles") or ""))
                owner_operator_ids.append(str(r.get("owner_operator_id") or ""))
                vecs.append(vec)
        except Exception:
            continue

    matrix = np.asarray(vecs, dtype=np.float32) if vecs else np.empty((0, embedder.EMBED_DIM), dtype=np.float32)
    new_cache = {
        "db_path": active_path,
        "index_version": index_version,
        "embed_model": model_name,
        "use_prefixes": use_prefixes,
        "matrix": matrix,
        "chunk_ids": np.asarray(chunk_ids, dtype=np.int64),
        "doc_types": np.asarray(doc_types, dtype=object),
        "source_tables": np.asarray(source_tables, dtype=object),
        "tenant_ids": np.asarray(tenant_ids, dtype=object),
        "acl_roles": np.asarray(acl_roles_list, dtype=object),
        "owner_operator_ids": np.asarray(owner_operator_ids, dtype=object),
    }
    with _CACHE_LOCK:
        _EMB_CACHE.clear()
        _EMB_CACHE.update(new_cache)
        return _EMB_CACHE


def _hit_from_row(r: dict[str, Any], *, similarity: float, score: float) -> dict[str, Any]:
    hit: dict[str, Any] = {
        "chunk_id": int(r["chunk_id"]),
        "doc_key": r["doc_key"],
        "doc_type": r["doc_type"],
        "source_table": r["source_table"],
        "chunk_index": int(r.get("chunk_index", 0)),
        "content": r["content"],
        "similarity": similarity,
        "score": score,
    }
    if (
        r.get("doc_type") == "uploaded_pdf"
        or r.get("acl_roles")
        or r.get("owner_operator_id")
    ):
        hit["tenant_id"] = str(r.get("tenant_id") or "default")
        hit["acl_roles"] = str(r.get("acl_roles") or "")
        hit["owner_operator_id"] = str(r.get("owner_operator_id") or "")
        try:
            meta = json.loads(r.get("metadata_json") or "{}")
            if isinstance(meta, dict):
                hit["metadata"] = meta
        except Exception:
            pass
    return hit


def _fetch_chunks_by_ids(conn: sqlite3.Connection, chunk_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not chunk_ids:
        return {}
    placeholders = ", ".join("?" for _ in chunk_ids)
    rows = rows_to_dicts(
        conn.execute(
            f"SELECT chunk_id, doc_key, doc_type, source_table, chunk_index, content, "
            f"tenant_id, acl_roles, owner_operator_id, metadata_json "
            f"FROM rag_chunks WHERE chunk_id IN ({placeholders})",
            chunk_ids,
        ).fetchall()
    )
    return {int(r["chunk_id"]): r for r in rows}


def _python_lexical_search(
    conn: sqlite3.Connection,
    query: str,
    tokens: list[str],
    *,
    top_k: int,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
    operator_id: str | None = None,
    tenant_id: str | None = None,
) -> list[dict[str, Any]]:
    where_sql, params, empty_scope = _build_role_where_sql(
        doc_type=doc_type,
        allowed_doc_types=allowed_doc_types,
        allowed_schema_relations=allowed_schema_relations,
        role=role,
        operator_id=operator_id,
        tenant_id=tenant_id,
    )
    if empty_scope or not tokens:
        return []
    clause = f"WHERE {where_sql}" if where_sql else ""
    candidates = rows_to_dicts(
        conn.execute(
            f"SELECT chunk_id, doc_key, doc_type, source_table, chunk_index, content, "
            f"tenant_id, acl_roles, owner_operator_id, metadata_json "
            f"FROM rag_chunks {clause}",
            params,
        ).fetchall()
    )
    scored: list[dict[str, Any]] = []
    for ch in candidates:
        sc = score_rag_chunk(query, ch, tokens)
        if sc > 0:
            scored.append(_hit_from_row(ch, similarity=0.0, score=round(float(sc), 4)))
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def keyword_search(
    query: str,
    *,
    top_k: int = 20,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
    operator_id: str | None = None,
    tenant_id: str | None = None,
) -> list[dict[str, Any]]:
    """Keyword search via FTS5 (quoted tokenize_query tokens joined with OR) with role + tenant + ACL SQL filter."""
    tokens = tokenize_query(query)
    if not tokens:
        return []
    limit = max(1, int(top_k or 20))

    conn = get_connection()
    try:
        fts_ready = _ensure_ready(conn)
        where_sql, role_params, empty_scope = _build_role_where_sql(
            doc_type=doc_type,
            allowed_doc_types=allowed_doc_types,
            allowed_schema_relations=allowed_schema_relations,
            role=role,
            operator_id=operator_id,
            tenant_id=tenant_id,
            table_alias="rc",
        )
        if empty_scope:
            return []

        if fts_ready:
            match_expr = " OR ".join(f'"{tok}"' for tok in tokens)
            extra_where = f" AND {where_sql}" if where_sql else ""
            sql = (
                "SELECT rc.chunk_id, rc.doc_key, rc.doc_type, rc.source_table, rc.chunk_index, rc.content, "
                "rc.tenant_id, rc.acl_roles, rc.owner_operator_id, rc.metadata_json, "
                "bm25(rag_chunks_fts) AS bm25_rank "
                "FROM rag_chunks_fts "
                "JOIN rag_chunks rc ON rc.chunk_id = rag_chunks_fts.rowid "
                f"WHERE rag_chunks_fts MATCH ?{extra_where} "
                "ORDER BY bm25_rank ASC "
                "LIMIT ?"
            )
            try:
                rows = rows_to_dicts(conn.execute(sql, [match_expr, *role_params, limit]).fetchall())
                return [
                    _hit_from_row(r, similarity=0.0, score=round(-float(r["bm25_rank"]), 4))
                    for r in rows
                ]
            except sqlite3.OperationalError as exc:
                logger.warning("FTS5 keyword_search failed; falling back to Python lexical scoring: %r", exc)

        return _python_lexical_search(
            conn,
            query,
            tokens,
            top_k=limit,
            doc_type=doc_type,
            allowed_doc_types=allowed_doc_types,
            allowed_schema_relations=allowed_schema_relations,
            role=role,
            operator_id=operator_id,
            tenant_id=tenant_id,
        )
    finally:
        conn.close()


def reciprocal_rank_fusion(
    vector_hits: list[dict[str, Any]],
    keyword_hits: list[dict[str, Any]],
    *,
    k: int = 60,
) -> list[dict[str, Any]]:
    """Merge ranked vector and keyword hit lists via RRF: score = sum(1 / (k + rank))."""
    by_id: dict[int, dict[str, Any]] = {}
    rrf_scores: dict[int, float] = {}

    for rank, hit in enumerate(vector_hits, start=1):
        cid = int(hit["chunk_id"])
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (k + rank))
        by_id[cid] = dict(hit)

    for rank, hit in enumerate(keyword_hits, start=1):
        cid = int(hit["chunk_id"])
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (k + rank))
        if cid not in by_id:
            entry = dict(hit)
            entry.setdefault("similarity", 0.0)
            by_id[cid] = entry

    merged: list[dict[str, Any]] = []
    for cid, hit in by_id.items():
        hit["score"] = round(rrf_scores[cid], 6)
        merged.append(hit)

    merged.sort(key=lambda x: (-x["score"], -float(x.get("similarity", 0.0)), int(x["chunk_id"])))
    return merged


def _vector_rank_only(
    conn: sqlite3.Connection,
    q_vec: np.ndarray,
    *,
    limit: int,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
    operator_id: str | None = None,
    tenant_id: str | None = None,
) -> list[dict[str, Any]]:
    cache = _get_cached_embeddings(conn)
    matrix: np.ndarray = cache["matrix"]
    if len(matrix) == 0:
        return []

    mask = _build_role_mask(
        cache["doc_types"],
        cache["source_tables"],
        doc_type=doc_type,
        allowed_doc_types=allowed_doc_types,
        allowed_schema_relations=allowed_schema_relations,
        tenant_ids=cache.get("tenant_ids"),
        acl_roles_arr=cache.get("acl_roles"),
        owner_operator_ids=cache.get("owner_operator_ids"),
        role=role,
        operator_id=operator_id,
        tenant_id=tenant_id,
    )
    if not np.any(mask):
        return []

    filtered_ids = cache["chunk_ids"][mask]
    filtered_mat = matrix[mask]
    sims = filtered_mat @ q_vec

    take = min(len(filtered_ids), max(limit, 20))
    top_pos = np.argsort(-sims, kind="stable")[:take]
    selected_ids = [int(filtered_ids[p]) for p in top_pos]
    chunk_rows = _fetch_chunks_by_ids(conn, selected_ids)

    ranked: list[dict[str, Any]] = []
    for p in top_pos:
        cid = int(filtered_ids[p])
        ch = chunk_rows.get(cid)
        if not ch:
            continue
        sim = float(sims[p])
        ranked.append(_hit_from_row(ch, similarity=round(sim, 4), score=round(sim, 4)))
    return ranked


async def vector_search(
    query: str,
    *,
    top_k: int = 6,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
    operator_id: str | None = None,
    tenant_id: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Retrieve RBAC-scoped chunks via hybrid vector + FTS5 RRF merge (or lexical-fallback)."""
    if allowed_doc_types is not None and not allowed_doc_types:
        return [], "none"

    limit = max(1, min(int(top_k or 6), 12))
    kw_hits = keyword_search(
        query,
        top_k=20,
        doc_type=doc_type,
        allowed_doc_types=allowed_doc_types,
        allowed_schema_relations=allowed_schema_relations,
        role=role,
        operator_id=operator_id,
        tenant_id=tenant_id,
    )

    conn = get_connection()
    try:
        _ensure_ready(conn)
        cache = _get_cached_embeddings(conn)
        has_embeddings = len(cache["matrix"]) > 0
        if has_embeddings:
            try:
                q_cache_key = (
                    embedder.EMBED_MODEL,
                    bool(embedder.EMBED_USE_PREFIXES),
                    normalize_question(query),
                )
                q_vec = QUESTION_EMBED_CACHE.get(q_cache_key)
                if q_vec is None:
                    q_vec = (await embed_texts_async([embedder.format_embed_query(query)]))[0]
                    QUESTION_EMBED_CACHE.set(q_cache_key, q_vec.copy())
                vec_hits = _vector_rank_only(
                    conn,
                    q_vec,
                    limit=limit,
                    doc_type=doc_type,
                    allowed_doc_types=allowed_doc_types,
                    allowed_schema_relations=allowed_schema_relations,
                    role=role,
                    operator_id=operator_id,
                    tenant_id=tenant_id,
                )
                merged = reciprocal_rank_fusion(vec_hits, kw_hits, k=60)
                return merged[:limit], embedder.EMBED_MODEL
            except Exception as exc:
                logger.warning("Embedding search failed; falling back to keyword results: %r", exc)
    finally:
        conn.close()

    return kw_hits[:limit], "lexical-fallback"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Embed rag_chunks with Ollama nomic-embed-text:latest")
    parser.add_argument("--index", action="store_true", help="Index missing or changed rag_chunks")
    parser.add_argument("--force", action="store_true", help="Re-embed all rag_chunks")
    args = parser.parse_args()
    if args.index or args.force:
        print(json.dumps(index_rag_chunks(force=args.force), indent=2))
    else:
        parser.print_help()
