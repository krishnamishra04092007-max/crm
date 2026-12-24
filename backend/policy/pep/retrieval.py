"""Retrieval PEP: role-filtered vector search and PDP-projected SQL execution."""
from __future__ import annotations

from typing import Any

from ...db.client import get_connection, rows_to_dicts
from ...query.context import build_projected_sql
from ...vectorstore.sqlite_store import vector_search
from ..pdp import PolicyDecision
from ..pdp.rag_rules import is_hit_visible_to_caller


def execute_projected_sql(
    decision: PolicyDecision,
    query_id: str,
    limit: int | None = None,
) -> tuple[str, list[str], list[dict[str, Any]]]:
    sql, columns = build_projected_sql(decision.projected_columns, query_id, limit, role=decision.role)
    conn = get_connection()
    try:
        rows = rows_to_dicts(conn.execute(sql).fetchall())
    finally:
        conn.close()
    return sql, columns, rows


async def retrieve_scoped_chunks(
    *,
    query: str,
    decision: PolicyDecision,
    top_k: int = 6,
    doc_type: str | None = None,
    operator_id: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Enforce role pre-filtering on doc_types and schema relations before similarity ranking."""
    hits, backend = await vector_search(
        query,
        top_k=max(1, min(int(top_k or 6), 12)),
        doc_type=doc_type,
        allowed_doc_types=list(decision.allowed_doc_types),
        allowed_schema_relations=list(decision.allowed_schema_relations),
        role=decision.role,
        operator_id=operator_id,
    )
    safe_hits = [
        h for h in hits if is_hit_visible_to_caller(decision.role, h, operator_id=operator_id)
    ]
    return safe_hits, backend
