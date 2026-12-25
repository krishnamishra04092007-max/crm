"""Append-only audit logging for RBAC, SQL, RAG, and CRM decisions."""
from __future__ import annotations

from typing import Any

from ..db.client import get_connection, rows_to_dicts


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
        row = conn.execute(
            """
            INSERT INTO public.audit_logs (actor_role, action, resource, decision, reason, request_detail, result_count)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING audit_id
            """,
            (role, action, resource, decision, reason, (request_detail or "")[:1000], int(result_count)),
        ).fetchone()
        conn.commit()
        return int(row["audit_id"]) if row else 0
    finally:
        conn.close()


def list_recent_audit_logs(limit: int = 50) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 200))
    conn = get_connection()
    try:
        return rows_to_dicts(
            conn.execute(
                """
                SELECT audit_id, event_ts::text AS event_ts, actor_role, action, resource,
                       decision, reason, request_detail, result_count
                FROM public.audit_logs
                ORDER BY audit_id DESC
                LIMIT %s
                """,
                (safe_limit,),
            ).fetchall()
        )
    finally:
        conn.close()
