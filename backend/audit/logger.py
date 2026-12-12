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
