"""Input PEP: enforces PDP decisions for CRM, SQL, and RAG endpoints."""
from __future__ import annotations

from typing import Any

import httpx
from fastapi.responses import JSONResponse

from ...audit.logger import log_audit_event
from ...db.client import get_connection, get_db_path
from ..pdp import evaluate_crm_access, evaluate_rag_access, evaluate_sql_access
from .output import enforce_output_policy
from .retrieval import execute_projected_sql, retrieve_scoped_chunks


def enforce_crm_access(session: dict[str, Any], resource: str, action: str) -> JSONResponse | None:
    decision = evaluate_crm_access(session["role"], resource, action)
    if decision.allowed:
        return None
    audit_id = log_audit_event(
        role=decision.role,
        action=decision.action,
        resource=decision.resource,
        decision="DENY",
        reason=decision.reason,
        request_detail=f"operator={session.get('operator_id', '')}",
        result_count=0,
    )
    return JSONResponse(
        {
            "error": decision.reason,
            "allowed": False,
            "decision": "DENY",
            "audit_id": audit_id,
            "reason": decision.reason,
        },
        status_code=403,
    )


def enforce_sql_query(
    role_input: str,
    query_id: str,
    limit: int | None = None,
    operator_id: str | None = None,
) -> dict[str, Any]:
    decision = evaluate_sql_access(role_input, query_id)
    prefix = f"operator={operator_id}; " if operator_id else ""

    if not decision.allowed:
        audit_id = log_audit_event(
            role=decision.role,
            action="sql_query",
            resource=decision.resource,
            decision="DENY",
            reason=decision.reason,
            request_detail=f"{prefix}query_id={query_id}",
            result_count=0,
        )
        return enforce_output_policy(
            decision.role,
            {
                "allowed": False,
                "decision": "DENY",
                "audit_id": audit_id,
                "role": decision.role,
                "query_id": query_id,
                "resource": decision.resource,
                "reason": decision.reason,
                "columns": [],
                "rows": [],
                "sql": None,
            },
            operator_id=operator_id,
            action="sql_query",
        )

    sql, columns, rows = execute_projected_sql(decision, query_id, limit)

    audit_id = log_audit_event(
        role=decision.role,
        action="sql_query",
        resource=decision.resource,
        decision="ALLOW",
        reason=decision.reason,
        request_detail=f"{prefix}query_id={query_id}; columns={','.join(columns)}",
        result_count=len(rows),
    )

    return enforce_output_policy(
        decision.role,
        {
            "allowed": True,
            "decision": "ALLOW",
            "audit_id": audit_id,
            "role": decision.role,
            "query_id": query_id,
            "resource": decision.resource,
            "reason": decision.reason,
            "columns": columns,
            "rows": rows,
            "sql": sql,
        },
        operator_id=operator_id,
        action="sql_query",
    )


async def enforce_rag_search(
    *,
    role: str,
    query: str,
    top_k: int = 6,
    doc_type: str | None = None,
    operator_id: str | None = None,
) -> dict[str, Any]:
    decision = evaluate_rag_access(role, query, doc_type)
    detail = f"[{operator_id}] {query}" if operator_id else query

    if not decision.allowed:
        audit_id = log_audit_event(
            role=decision.role,
            action="rag_search",
            resource=decision.resource,
            decision="DENY",
            reason=decision.reason,
            request_detail=detail,
            result_count=0,
        )
        return enforce_output_policy(
            decision.role,
            {
                "allowed": False,
                "decision": "DENY",
                "audit_id": audit_id,
                "role": decision.role,
                "resource": decision.resource,
                "reason": decision.reason,
                "allowed_doc_types": [],
                "hits": [],
            },
            operator_id=operator_id,
            action="rag_search",
        )

    allowed_docs = list(decision.allowed_doc_types)
    hits, embed_backend = await retrieve_scoped_chunks(
        query=query,
        decision=decision,
        top_k=top_k,
        doc_type=doc_type,
    )

    audit_id = log_audit_event(
        role=decision.role,
        action="rag_search",
        resource=decision.resource,
        decision="ALLOW",
        reason=f"{decision.reason} [embed={embed_backend}]",
        request_detail=detail,
        result_count=len(hits),
    )

    return enforce_output_policy(
        decision.role,
        {
            "allowed": True,
            "decision": "ALLOW",
            "audit_id": audit_id,
            "role": decision.role,
            "resource": decision.resource,
            "reason": decision.reason,
            "embed_model": embed_backend,
            "allowed_doc_types": allowed_docs,
            "hits": hits,
        },
        operator_id=operator_id,
        action="rag_search",
    )


async def get_health_status() -> dict[str, Any]:
    from ...llm.chat_client import CHAT_MODEL
    from ...llm.embedder import EMBED_MODEL, OLLAMA_URL, is_local_ollama_url

    chat_model = CHAT_MODEL
    pg_ok = False
    indexed_chunks = 0
    embedded_chunks = 0
    ollama_ready = False
    installed_models: list[str] = []

    try:
        conn = get_connection()
        try:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM philco.passage").fetchone()
            indexed_chunks = int(row["cnt"]) if row else 0
            has_emb = conn.execute("SELECT to_regclass('philco.embedding') AS name").fetchone()
            if has_emb and has_emb["name"]:
                emb_row = conn.execute("SELECT COUNT(*) AS cnt FROM philco.embedding").fetchone()
                embedded_chunks = int(emb_row["cnt"]) if emb_row else 0
            pg_ok = True
        finally:
            conn.close()
    except Exception:
        pg_ok = False

    try:
        async with httpx.AsyncClient(trust_env=not is_local_ollama_url(OLLAMA_URL), timeout=1.5) as client:
            res = await client.get(f"{OLLAMA_URL}/api/tags")
            if res.status_code == 200:
                ollama_ready = True
                installed_models = [m.get("name", "") for m in (res.json().get("models") or []) if m.get("name")]
    except Exception:
        ollama_ready = False

    return {
        "pep": "active",
        "runtime": "python-fastapi",
        "database_backend": "postgresql",
        "database_path": str(get_db_path()),
        "postgres_ready": pg_ok,
        "sqlite_ready": pg_ok,
        "indexed_chunks": indexed_chunks,
        "embedded_chunks": embedded_chunks,
        "embed_model": EMBED_MODEL,
        "chat_model": chat_model,
        "ollama_ready": ollama_ready,
        "installed_models": installed_models,
    }
