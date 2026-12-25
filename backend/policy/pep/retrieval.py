"""Retrieval PEP: role-filtered vector/lexical search and PDP-projected SQL execution."""
from __future__ import annotations

from typing import Any

from ...db.client import get_connection, rows_to_dicts
from ...query.context import build_projected_sql
from ...vectorstore import vector_search
from ..pdp import PolicyDecision


def execute_projected_sql(
    decision: PolicyDecision,
    query_id: str,
    limit: int | None = None,
) -> tuple[str, list[str], list[dict[str, Any]]]:
    sql, columns = build_projected_sql(decision.projected_columns, query_id, limit, role=decision.role)
    conn = get_connection(role=decision.role)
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
) -> tuple[list[dict[str, Any]], str]:
    """Enforce role pre-filtering on doc_types and PostgreSQL RLS before similarity ranking."""
    return await vector_search(
        query,
        top_k=max(1, min(int(top_k or 6), 12)),
        doc_type=doc_type,
        allowed_doc_types=list(decision.allowed_doc_types),
        allowed_schema_relations=list(decision.allowed_schema_relations),
        role=decision.role,
    )
