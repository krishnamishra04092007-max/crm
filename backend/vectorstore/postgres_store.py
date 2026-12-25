"""PostgreSQL Full-Text (tsvector) and pgvector Hybrid Retrieval for Philco."""
from __future__ import annotations

import logging
import re
from typing import Any

from ..db.client import get_connection, rows_to_dicts

logger = logging.getLogger(__name__)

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
    text = f"{chunk.get('doc_key', '')} {chunk.get('doc_type', '')} {chunk.get('content', '')}".lower()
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


def clear_embedding_cache() -> None:
    return None


def ensure_rag_indexes() -> None:
    """Verify PostgreSQL Philco schema availability without blocking startup if DB is offline."""
    try:
        conn = get_connection(ensure_audit=False)
        try:
            conn.execute("SELECT to_regclass('philco.passage')").fetchone()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("Philco PostgreSQL check skipped during startup: %r", exc)


def get_rag_index_version() -> str:
    try:
        conn = get_connection(ensure_audit=False)
        try:
            row = conn.execute(
                "SELECT left(content_sha256, 12) AS ver FROM philco.dataset_release WHERE id = 1"
            ).fetchone()
            return str(row["ver"]) if row and row.get("ver") else "1"
        finally:
            conn.close()
    except Exception:
        return "1"


def reciprocal_rank_fusion(
    *result_lists: list[dict[str, Any]],
    k: int = 60,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    scores: dict[str, float] = {}
    for results in result_lists:
        for rank, row in enumerate(results, 1):
            key = str(row.get("doc_key") or row.get("chunk_id"))
            found[key] = row
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    ordered = sorted(found, key=lambda key: (-scores[key], key))
    out: list[dict[str, Any]] = []
    for key in ordered[:top_k]:
        item = dict(found[key])
        item["score"] = round(scores[key], 6)
        out.append(item)
    return out


def _search_passages_lexical(
    conn: Any,
    query: str,
    limit: int,
    allowed_roles: list[str],
) -> list[dict[str, Any]]:
    rows = rows_to_dicts(
        conn.execute(
            """
            WITH q AS (SELECT websearch_to_tsquery('english', %s) AS terms)
            SELECT p.id, p.task_id, p.section, p.kind, p.title, p.body,
                   'philco:task:' || p.task_id || '#section-' || p.section AS citation,
                   ts_rank_cd(p.search_vector, q.terms) AS score
            FROM philco.passage p
            CROSS JOIN q
            WHERE p.search_vector @@ q.terms
            ORDER BY score DESC, p.id ASC
            LIMIT %s
            """,
            (query, limit),
        ).fetchall()
    )
    hits: list[dict[str, Any]] = []
    for r in rows:
        hits.append(
            {
                "chunk_id": f"passage:{r['id']}",
                "doc_key": r["citation"],
                "doc_type": "passage",
                "source_table": "philco.passage",
                "content": f"{r['title']}\n\n{r['body']}",
                "score": float(r["score"] or 0.0),
                "metadata": {
                    "citation": r["citation"],
                    "task_id": r["task_id"],
                    "section": r["section"],
                    "kind": r["kind"],
                    "access": {"allowed_roles": allowed_roles},
                },
            }
        )
    return hits


def _search_knowledge_lexical(
    conn: Any,
    query: str,
    limit: int,
    allowed_doc_types: set[str],
    allowed_roles: list[str],
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    if "handbook" in allowed_doc_types:
        hb_rows = rows_to_dicts(
            conn.execute(
                """
                WITH q AS (SELECT websearch_to_tsquery('english', %s) AS terms)
                SELECT h.id, h.category, h.title, h.summary, h.steps::text AS steps_text,
                       ts_rank_cd(to_tsvector('english', h.title || ' ' || h.summary || ' ' || h.steps::text), q.terms) AS score
                FROM philco.handbook h
                CROSS JOIN q
                WHERE to_tsvector('english', h.title || ' ' || h.summary || ' ' || h.steps::text) @@ q.terms
                ORDER BY score DESC, h.id ASC
                LIMIT %s
                """,
                (query, limit),
            ).fetchall()
        )
        for r in hb_rows:
            cit = f"philco:handbook:{r['id']}"
            hits.append(
                {
                    "chunk_id": cit,
                    "doc_key": cit,
                    "doc_type": "handbook",
                    "source_table": "philco.handbook",
                    "content": f"[{r['category']}] {r['title']}: {r['summary']}",
                    "score": float(r["score"] or 0.0),
                    "metadata": {
                        "citation": cit,
                        "access": {"allowed_roles": allowed_roles},
                    },
                }
            )

    if "faq" in allowed_doc_types:
        faq_rows = rows_to_dicts(
            conn.execute(
                """
                WITH q AS (SELECT websearch_to_tsquery('english', %s) AS terms)
                SELECT f.id, f.question, f.answer,
                       ts_rank_cd(to_tsvector('english', f.question || ' ' || f.answer), q.terms) AS score
                FROM philco.faqs f
                CROSS JOIN q
                WHERE to_tsvector('english', f.question || ' ' || f.answer) @@ q.terms
                ORDER BY score DESC, f.id ASC
                LIMIT %s
                """,
                (query, limit),
            ).fetchall()
        )
        for r in faq_rows:
            cit = f"philco:faq:{r['id']}"
            hits.append(
                {
                    "chunk_id": cit,
                    "doc_key": cit,
                    "doc_type": "faq",
                    "source_table": "philco.faqs",
                    "content": f"Q: {r['question']}\nA: {r['answer']}",
                    "score": float(r["score"] or 0.0),
                    "metadata": {
                        "citation": cit,
                        "access": {"allowed_roles": allowed_roles},
                    },
                }
            )
    return hits


def keyword_search(
    query: str,
    *,
    top_k: int = 6,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
) -> list[dict[str, Any]]:
    del allowed_schema_relations
    allowed_set = set(allowed_doc_types or ["passage", "handbook", "faq", "schema"])
    if doc_type:
        allowed_set = {doc_type} if doc_type in allowed_set else set()
    if not allowed_set:
        return []

    allowed_roles = [role] if role else ["intern", "hr", "manager"]
    conn = get_connection(role=role)
    try:
        results: list[dict[str, Any]] = []
        if "passage" in allowed_set:
            results.extend(_search_passages_lexical(conn, query, top_k, allowed_roles))
        results.extend(_search_knowledge_lexical(conn, query, top_k, allowed_set, allowed_roles))
        results.sort(key=lambda item: (-float(item.get("score") or 0.0), str(item.get("doc_key") or "")))
        return results[:top_k]
    finally:
        conn.close()


async def vector_search(
    query: str,
    *,
    top_k: int = 6,
    doc_type: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_schema_relations: list[str] | None = None,
    role: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Execute RLS-scoped PostgreSQL tsvector search across Philco passages, handbook, and FAQs."""
    hits = keyword_search(
        query,
        top_k=top_k,
        doc_type=doc_type,
        allowed_doc_types=allowed_doc_types,
        allowed_schema_relations=allowed_schema_relations,
        role=role,
    )
    return hits, "postgres-tsvector"
