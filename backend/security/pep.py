from __future__ import annotations

import hmac
import os
import re
from typing import Any

import httpx

from fastapi.responses import JSONResponse

from ..db.client import get_connection, get_db_path, rows_to_dicts
from .pdp import (
    DEMO_CREDENTIALS,
    RAG_DOC_TYPES_BY_ROLE,
    SCHEMA_RELATIONS_BY_ROLE,
    build_projected_sql,
    create_session_token,
    evaluate_crm_access,
    evaluate_rag_access,
    evaluate_sql_access,
    get_demo_pin,
    is_demo_switch_allowed,
    validate_role,
    verify_captcha_challenge,
    verify_session_token,
)

SESSION_COOKIE_NAME = "crm_rbac_session"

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


def log_audit_event(
    *,
    role: str,
    action: str,
    resource: str,
    decision: str,
    reason: str,
    request_detail: str = "",
    result_count: int = 0,
) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO audit_logs (actor_role, action, resource, decision, reason, request_detail, result_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (role, action, resource, decision, reason, (request_detail or "")[:1000], int(result_count)),
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def verify_role_credentials(
    *,
    role: str,
    operator_id: str = "",
    pin: str = "",
    captcha_input: str = "",
    captcha_token: str = "",
    quick_switch: bool = False,
) -> dict[str, Any]:
    normalized_role = validate_role(role)
    spec = DEMO_CREDENTIALS[normalized_role]
    resolved_operator = spec["display_id"]

    if quick_switch:
        if not is_demo_switch_allowed():
            reason = "Quick role switching is disabled unless ALLOW_DEMO_SWITCH=true."
            audit_id = log_audit_event(
                role=normalized_role,
                action="auth_verify",
                resource=f"gateway:{normalized_role}",
                decision="DENY",
                reason=reason,
                request_detail=f"operator={resolved_operator}; mode=quick_switch",
                result_count=0,
            )
            return {
                "verified": False,
                "decision": "DENY",
                "status_code": 403,
                "audit_id": audit_id,
                "reason": reason,
            }
    else:
        op_clean = (operator_id or "").strip().lower()
        pin_clean = (pin or "").strip()

        try:
            verify_captcha_challenge(captcha_token or "", captcha_input or "")
        except Exception as exc:
            msg = str(exc) or "Invalid CAPTCHA."
            audit_id = log_audit_event(
                role=normalized_role,
                action="auth_verify",
                resource=f"gateway:{normalized_role}",
                decision="DENY",
                reason=msg,
                request_detail=f"operator={op_clean or 'blank'}",
                result_count=0,
            )
            return {"verified": False, "decision": "DENY", "status_code": 401, "audit_id": audit_id, "reason": msg}

        expected_pin = get_demo_pin(normalized_role)
        if not expected_pin or op_clean not in spec["operator_ids"] or not hmac.compare_digest(pin_clean, expected_pin):
            reason = f"Invalid Operator ID or Security PIN for role '{normalized_role}'."
            audit_id = log_audit_event(
                role=normalized_role,
                action="auth_verify",
                resource=f"gateway:{normalized_role}",
                decision="DENY",
                reason=reason,
                request_detail=f"operator={op_clean or 'blank'}",
                result_count=0,
            )
            return {"verified": False, "decision": "DENY", "status_code": 401, "audit_id": audit_id, "reason": reason}

        resolved_operator = (operator_id or "").strip()

    token, exp = create_session_token(normalized_role, resolved_operator)
    mode_note = "Quick Test Switcher" if quick_switch else "Role ID / PIN + CAPTCHA"
    reason = f"Verified '{resolved_operator}' as '{normalized_role}' via {mode_note}."
    audit_id = log_audit_event(
        role=normalized_role,
        action="auth_verify",
        resource=f"gateway:{normalized_role}",
        decision="ALLOW",
        reason=reason,
        request_detail=f"operator={resolved_operator}; mode={mode_note}",
        result_count=1,
    )

    return {
        "verified": True,
        "decision": "ALLOW",
        "audit_id": audit_id,
        "session_token": token,
        "operator_id": resolved_operator,
        "role": normalized_role,
        "expires_at": exp,
        "reason": reason,
        "allowed_doc_types": list(RAG_DOC_TYPES_BY_ROLE[normalized_role]),
        "allowed_relations": list(SCHEMA_RELATIONS_BY_ROLE[normalized_role]),
    }


def extract_session(authorization: str | None = None, cookie_token: str | None = None) -> dict[str, Any] | None:
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif cookie_token:
        token = cookie_token.strip()
    if not token:
        return None
    try:
        return verify_session_token(token)
    except Exception:
        return None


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
        return {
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
        }

    sql, columns = build_projected_sql(decision.role, query_id, limit)
    conn = get_connection()
    try:
        rows = rows_to_dicts(conn.execute(sql).fetchall())
    finally:
        conn.close()

    audit_id = log_audit_event(
        role=decision.role,
        action="sql_query",
        resource=decision.resource,
        decision="ALLOW",
        reason=decision.reason,
        request_detail=f"{prefix}query_id={query_id}; columns={','.join(columns)}",
        result_count=len(rows),
    )

    return {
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
    }


async def enforce_rag_search(
    *,
    role: str,
    query: str,
    top_k: int = 6,
    doc_type: str | None = None,
    operator_id: str | None = None,
) -> dict[str, Any]:
    from ..rag.vector_store import vector_search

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
        return {
            "allowed": False,
            "decision": "DENY",
            "audit_id": audit_id,
            "role": decision.role,
            "resource": decision.resource,
            "reason": decision.reason,
            "allowed_doc_types": [],
            "hits": [],
        }

    allowed_docs = list(decision.allowed_doc_types)
    hits, embed_backend = await vector_search(
        query,
        top_k=max(1, min(int(top_k or 6), 12)),
        doc_type=doc_type,
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=list(decision.allowed_schema_relations),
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

    return {
        "allowed": True,
        "decision": "ALLOW",
        "audit_id": audit_id,
        "role": decision.role,
        "resource": decision.resource,
        "reason": decision.reason,
        "embed_model": embed_backend,
        "allowed_doc_types": allowed_docs,
        "hits": hits,
    }


def list_recent_audit_logs(limit: int = 50) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 200))
    conn = get_connection()
    try:
        return rows_to_dicts(
            conn.execute(
                """
                SELECT audit_id, event_ts, actor_role, action, resource, decision, reason, request_detail, result_count
                FROM audit_logs
                ORDER BY audit_id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        )
    finally:
        conn.close()


async def get_health_status() -> dict[str, Any]:
    from ..rag.vector_store import EMBED_MODEL, OLLAMA_URL, is_local_ollama_url

    chat_model = os.getenv("CHAT_MODEL", "gemma4:12b")
    sqlite_ok = False
    indexed_chunks = 0
    embedded_chunks = 0
    ollama_ready = False
    installed_models: list[str] = []

    try:
        conn = get_connection()
        try:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM rag_chunks").fetchone()
            indexed_chunks = int(row["cnt"]) if row else 0
            emb_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM rag_chunks WHERE embedding_model = ? AND embedding_json <> ''",
                (EMBED_MODEL,),
            ).fetchone()
            embedded_chunks = int(emb_row["cnt"]) if emb_row else 0
            sqlite_ok = True
        finally:
            conn.close()
    except Exception:
        sqlite_ok = False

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
        "database_path": str(get_db_path()),
        "sqlite_ready": sqlite_ok,
        "indexed_chunks": indexed_chunks,
        "embedded_chunks": embedded_chunks,
        "embed_model": EMBED_MODEL,
        "chat_model": chat_model,
        "ollama_ready": ollama_ready,
        "installed_models": installed_models,
    }
