"""Append-only audit logging backed by philco.audit_log."""
from __future__ import annotations

import json
import logging
from typing import Any

from psycopg.rows import dict_row

from .db import scoped, system

logger = logging.getLogger("philco.audit")


def record_audit(
    action: str,
    *,
    outcome: str,
    actor_user_id: str | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
    target: str | None = None,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if outcome not in {"allow", "deny", "error"}:
        outcome = "error"
    payload = json.dumps(detail or {})
    try:
        with system() as conn:
            conn.execute(
                "INSERT INTO philco.audit_log "
                "(actor_user_id, actor_email, actor_role, action, target, detail, outcome) "
                "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)",
                (actor_user_id, actor_email, actor_role, action, target, payload, outcome),
            )
    except Exception:
        logger.exception("Failed to write philco.audit_log entry for action=%s", action)
        return None
    return {
        "action": action,
        "target": target,
        "outcome": outcome,
        "actorEmail": actor_email,
        "actorRole": actor_role,
        "detail": detail or {},
    }


def list_audit_entries(*, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    with scoped("manager") as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(
                "SELECT id, at, actor_user_id, actor_email, actor_role, action, target, detail, outcome "
                "FROM philco.audit_log ORDER BY id DESC LIMIT %s OFFSET %s",
                (limit, offset),
            ).fetchall()
    entries: list[dict[str, Any]] = []
    for r in rows:
        det = r.get("detail") or {}
        entries.append(
            {
                "id": str(r["id"]),
                "timestamp": int(r["at"].timestamp() * 1000),
                "userName": det.get("userName") or (r["actor_email"] or "anonymous"),
                "userEmail": r["actor_email"] or "",
                "role": r["actor_role"] or "intern",
                "query": det.get("query") or r["action"],
                "responseTitle": det.get("responseTitle") or (r["target"] or r["action"]),
                "responseSummary": det.get("responseSummary") or "",
                "restricted": r["outcome"] == "deny",
                "taskId": det.get("taskId"),
                "action": r["action"],
                "target": r["target"],
                "outcome": r["outcome"],
                "detail": det,
            }
        )
    return entries
