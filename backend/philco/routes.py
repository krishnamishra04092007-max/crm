"""REST API routes under /api/philco matching the Philco frontend contract."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg import errors as pg_errors
from psycopg.rows import dict_row
from pydantic import BaseModel

from .audit import list_audit_entries, record_audit
from .config import get_cookie_secure
from .copilot import run_philco_copilot
from .db import ALLOWED_ROLES, scoped, system
from .mapping import (
    ALLOWED_TASK_COLUMNS_BASE,
    MANAGER_TASK_COLUMNS,
    map_task_row,
    map_user_row,
    normalize_task_status,
)
from .security import (
    COOKIE_NAME,
    DUMMY_PASSWORD_HASH,
    LOGIN_THROTTLE,
    create_session_cookie,
    decode_session_cookie,
    hash_password,
    validate_password_policy,
    verify_password,
)

router = APIRouter(prefix="/api/philco")

MAX_AUDIT_POST_BYTES = 4096
RESERVED_AUDIT_PREFIXES = ("auth_", "user_", "task_", "rbac_", "copilot_", "audit_")
_ROLE_LABEL_MAP = {
    "manager": "manager",
    "manager · full access": "manager",
    "managing partner": "manager",
    "hr": "hr",
    "hr · partial access": "hr",
    "hr operations": "hr",
    "intern": "intern",
    "intern · task team 1 only": "intern",
    "task team 1": "intern",
    "paralegal": "intern",
}
_STALE_SESSION_AUDIT_LOCK = threading.Lock()
_STALE_SESSION_LAST_AUDIT: dict[str, float] = {}


class LoginRequest(BaseModel):
    email: str
    password: str
    captchaToken: str | None = None


class PasswordChangeRequest(BaseModel):
    currentPassword: str
    newPassword: str


class CreateUserRequest(BaseModel):
    creatorRole: str | None = None
    email: str
    roleLabel: str = "Intern"
    displayName: str | None = None
    password: str
    starterTeam: str | None = None


class TaskStatusUpdateRequest(BaseModel):
    status: str


class CopilotQueryRequest(BaseModel):
    query: str
    role: str | None = None
    liveTasks: list[Any] | None = None
    userName: str | None = None
    taskIds: list[str] | None = None


def _set_session_cookie(response: Response, user_id: str, session_version: int) -> None:
    token = create_session_cookie(user_id, session_version)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=get_cookie_secure(),
        path="/",
    )


def _role_from_label(role_label: str) -> str:
    low = (role_label or "").strip().lower()
    mapped = _ROLE_LABEL_MAP.get(low)
    if mapped is None:
        raise HTTPException(status_code=400, detail="Unknown role label.")
    return mapped


def _should_audit_stale_session(user_id: str) -> bool:
    now = time.monotonic()
    with _STALE_SESSION_AUDIT_LOCK:
        last = _STALE_SESSION_LAST_AUDIT.get(user_id)
        if last is not None and (now - last) < 60.0:
            return False
        _STALE_SESSION_LAST_AUDIT[user_id] = now
        return True


def require_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(COOKIE_NAME, "")
    decoded = decode_session_cookie(token)
    if not decoded:
        raise HTTPException(status_code=401, detail="Authentication required.")

    user_id = str(decoded["user_id"])
    with system() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(
                "SELECT id, email, display_name, role, active, session_version "
                "FROM philco.app_user WHERE id = %s",
                (user_id,),
            ).fetchone()

    if (
        not row
        or not row["active"]
        or int(row["session_version"]) != int(decoded["session_version"])
        or row["role"] not in ALLOWED_ROLES
    ):
        if row and _should_audit_stale_session(str(row["id"])):
            record_audit(
                "auth_session",
                outcome="deny",
                actor_user_id=str(row["id"]),
                actor_email=row["email"],
                actor_role=row["role"],
                target=request.url.path,
                detail={"reason": "inactive_or_stale_session"},
            )
        raise HTTPException(status_code=401, detail="Session is invalid or expired.")

    return {
        "id": str(row["id"]),
        "email": row["email"],
        "display_name": row["display_name"],
        "role": row["role"],
        "session_version": int(row["session_version"]),
    }


def _require_roles(user: dict[str, Any], allowed: set[str], target: str) -> None:
    if user["role"] not in allowed:
        record_audit(
            "rbac_deny",
            outcome="deny",
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            target=target,
            detail={"allowed": sorted(allowed)},
        )
        raise HTTPException(status_code=403, detail="Access denied for your role.")


@router.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with system() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ok", "database": "reachable"}
    except Exception:
        response.status_code = 503
        return {"status": "error", "database": "unreachable"}


@router.post("/auth/login")
def login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    email = body.email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"

    if LOGIN_THROTTLE.is_blocked(email, client_ip):
        record_audit(
            "auth_login",
            outcome="deny",
            actor_email=email,
            target="auth/login",
            detail={"reason": "throttled"},
        )
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Please try again later.",
        )

    with system() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(
                "SELECT id, email, display_name, role, password_hash, active, session_version "
                "FROM philco.app_user WHERE lower(email) = lower(%s)",
                (email,),
            ).fetchone()

    if not row:
        verify_password(body.password, DUMMY_PASSWORD_HASH)
        LOGIN_THROTTLE.record_failure(email, client_ip)
        record_audit(
            "auth_login",
            outcome="deny",
            actor_email=email,
            target="auth/login",
            detail={"reason": "invalid_credentials"},
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not verify_password(body.password, row["password_hash"]) or not row["active"]:
        LOGIN_THROTTLE.record_failure(email, client_ip)
        record_audit(
            "auth_login",
            outcome="deny",
            actor_user_id=str(row["id"]),
            actor_email=row["email"],
            actor_role=row["role"],
            target="auth/login",
            detail={"reason": "invalid_credentials"},
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    LOGIN_THROTTLE.clear_email(email)
    with system() as conn:
        conn.execute(
            "UPDATE philco.app_user SET last_login_at = now() WHERE id = %s",
            (row["id"],),
        )

    _set_session_cookie(response, str(row["id"]), int(row["session_version"]))
    record_audit(
        "auth_login",
        outcome="allow",
        actor_user_id=str(row["id"]),
        actor_email=row["email"],
        actor_role=row["role"],
        target="auth/login",
    )
    return {"user": map_user_row(row)}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> Response:
    decoded = decode_session_cookie(request.cookies.get(COOKIE_NAME, ""))
    if decoded:
        with system() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                row = cur.execute(
                    "SELECT id, email, role FROM philco.app_user WHERE id = %s",
                    (str(decoded["user_id"]),),
                ).fetchone()
        if row:
            record_audit(
                "auth_logout",
                outcome="allow",
                actor_user_id=str(row["id"]),
                actor_email=row["email"],
                actor_role=row["role"],
                target="auth/logout",
            )
    response.delete_cookie(key=COOKIE_NAME, path="/")
    response.status_code = 204
    return response


@router.get("/auth/me")
def me(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    return {"user": map_user_row(user)}


@router.post("/auth/password")
def change_password(
    body: PasswordChangeRequest,
    response: Response,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    with system() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute(
                "SELECT id, email, display_name, role, password_hash, session_version "
                "FROM philco.app_user WHERE id = %s",
                (user["id"],),
            ).fetchone()

    if not row or not verify_password(body.currentPassword, row["password_hash"]):
        record_audit(
            "auth_password_change",
            outcome="deny",
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            target="auth/password",
            detail={"reason": "wrong_current_password"},
        )
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    err = validate_password_policy(body.newPassword)
    if err:
        raise HTTPException(status_code=400, detail=err)
    if body.newPassword == body.currentPassword:
        raise HTTPException(status_code=400, detail="New password must be different from current password.")

    new_hash = hash_password(body.newPassword)
    with system() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            updated = cur.execute(
                "UPDATE philco.app_user "
                "SET password_hash = %s, session_version = session_version + 1 "
                "WHERE id = %s "
                "RETURNING id, email, display_name, role, session_version",
                (new_hash, user["id"]),
            ).fetchone()

    assert updated is not None
    _set_session_cookie(response, str(updated["id"]), int(updated["session_version"]))
    record_audit(
        "auth_password_change",
        outcome="allow",
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        target="auth/password",
    )
    return {"account": map_user_row(updated)}


@router.get("/users")
def list_users(user: dict[str, Any] = Depends(require_user)) -> list[dict[str, Any]]:
    _require_roles(user, {"manager", "hr"}, "users")
    with system() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if user["role"] == "hr":
                rows = cur.execute(
                    "SELECT email, display_name, role FROM philco.app_user "
                    "WHERE active = true AND role = 'intern' ORDER BY lower(email)"
                ).fetchall()
            else:
                rows = cur.execute(
                    "SELECT email, display_name, role FROM philco.app_user "
                    "WHERE active = true ORDER BY lower(email)"
                ).fetchall()
    return [map_user_row(r) for r in rows]


@router.post("/users")
def create_user(
    body: CreateUserRequest,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    _require_roles(user, {"manager", "hr"}, "users")
    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Enter a valid work email.")

    target_role = _role_from_label(body.roleLabel)
    if user["role"] == "hr" and target_role != "intern":
        record_audit(
            "user_create",
            outcome="deny",
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            target=email,
            detail={"requested_role": target_role},
        )
        raise HTTPException(status_code=403, detail="HR may only create intern accounts.")

    err = validate_password_policy(body.password)
    if err:
        raise HTTPException(status_code=400, detail=err)

    display_name = (body.displayName or "").strip() or email.split("@", 1)[0]
    pw_hash = hash_password(body.password)

    try:
        with system() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                created = cur.execute(
                    "INSERT INTO philco.app_user (email, display_name, role, password_hash) "
                    "VALUES (%s, %s, %s, %s) "
                    "RETURNING email, display_name, role",
                    (email, display_name, target_role, pw_hash),
                ).fetchone()
    except pg_errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="That work email already has an account.")

    assert created is not None
    record_audit(
        "user_create",
        outcome="allow",
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        target=email,
        detail={"created_role": target_role},
    )
    return {"account": map_user_row(created)}


@router.delete("/users/{email}", status_code=204)
def delete_user(email: str, user: dict[str, Any] = Depends(require_user)) -> Response:
    _require_roles(user, {"manager", "hr"}, f"users/{email}")
    target_email = email.strip().lower()

    with system() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            target = cur.execute(
                "SELECT id, email, role, active FROM philco.app_user WHERE lower(email) = lower(%s)",
                (target_email,),
            ).fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="User not found.")

            if user["role"] == "hr" and target["role"] != "intern":
                record_audit(
                    "user_delete",
                    outcome="deny",
                    actor_user_id=user["id"],
                    actor_email=user["email"],
                    actor_role=user["role"],
                    target=target["email"],
                    detail={"target_role": target["role"]},
                )
                raise HTTPException(status_code=403, detail="HR may only remove intern accounts.")

            if str(target["id"]) == user["id"]:
                raise HTTPException(status_code=400, detail="Cannot delete your own account.")

            if target["role"] == "manager" and target["active"]:
                active_mgrs = cur.execute(
                    "SELECT count(*) AS cnt FROM philco.app_user WHERE role = 'manager' AND active = true"
                ).fetchone()["cnt"]
                if int(active_mgrs) <= 1:
                    raise HTTPException(status_code=400, detail="Cannot delete the last active manager.")

            try:
                with conn.transaction():
                    cur.execute("DELETE FROM philco.app_user WHERE id = %s", (target["id"],))
            except pg_errors.ForeignKeyViolation:
                cur.execute(
                    "UPDATE philco.app_user SET active = false, session_version = session_version + 1 WHERE id = %s",
                    (target["id"],),
                )

    record_audit(
        "user_delete",
        outcome="allow",
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        target=target["email"],
        detail={"deleted_role": target["role"]},
    )
    return Response(status_code=204)


@router.get("/tasks")
def list_tasks(
    response: Response,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    team: str | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None),
    user: dict[str, Any] = Depends(require_user),
) -> list[dict[str, Any]]:
    include_rate = user["role"] == "manager"
    cols = MANAGER_TASK_COLUMNS if include_rate else ALLOWED_TASK_COLUMNS_BASE
    col_sql = ", ".join(cols)

    where_clauses: list[str] = []
    params: list[Any] = []
    if team:
        where_clauses.append("team = %s")
        params.append(team)
    if status:
        norm_st = normalize_task_status(status)
        if not norm_st:
            raise HTTPException(status_code=400, detail="Invalid task status filter.")
        where_clauses.append("status = %s")
        params.append(norm_st)
    if q and q.strip():
        like = f"%{q.strip()}%"
        where_clauses.append("(id ILIKE %s OR title ILIKE %s OR summary ILIKE %s)")
        params.extend([like, like, like])

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    with scoped(user["role"]) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            total = cur.execute(
                f"SELECT count(id) AS cnt FROM philco.tasks {where_sql}",
                params,
            ).fetchone()["cnt"]
            rows = cur.execute(
                f"SELECT {col_sql} FROM philco.tasks {where_sql} ORDER BY id LIMIT %s OFFSET %s",
                [*params, limit, offset],
            ).fetchall()

    response.headers["X-Total-Count"] = str(total)
    return [map_task_row(r, include_rate=include_rate) for r in rows]


@router.patch("/tasks/{task_id}/status")
def update_task_status(
    task_id: str,
    body: TaskStatusUpdateRequest,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, str]:
    new_status = normalize_task_status(body.status)
    if not new_status:
        raise HTTPException(status_code=400, detail="Invalid task status.")

    try:
        with scoped(user["role"]) as conn:
            row = conn.execute(
                "UPDATE philco.tasks SET status = %s WHERE id = %s RETURNING id, status",
                (new_status, task_id),
            ).fetchone()
    except (pg_errors.InsufficientPrivilege, pg_errors.RaiseException) as exc:
        record_audit(
            "task_status_update",
            outcome="deny",
            actor_user_id=user["id"],
            actor_email=user["email"],
            actor_role=user["role"],
            target=task_id,
            detail={"requested_status": new_status, "reason": exc.diag.message_primary or "denied"},
        )
        raise HTTPException(status_code=403, detail="Task status transition not permitted for your role.")

    if not row:
        raise HTTPException(status_code=404, detail="Task not found.")

    record_audit(
        "task_status_update",
        outcome="allow",
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        target=str(row[0]),
        detail={"status": str(row[1])},
    )
    return {"id": str(row[0]), "status": str(row[1])}


@router.get("/workspace")
def get_workspace(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    role = user["role"]
    practice_areas: list[dict[str, Any]] = []
    billing_rates: list[dict[str, Any]] = []
    clients: list[dict[str, Any]] = []
    matters: list[dict[str, Any]] = []
    totals: dict[str, int] = {}

    with scoped(role) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            rel = cur.execute(
                "SELECT generator_version, as_of FROM philco.dataset_release WHERE id = 1"
            ).fetchone() if role == "manager" else None

            if role == "manager":
                practice_areas = cur.execute(
                    "SELECT id, name, description, billing_model AS \"billingModel\", "
                    "headcount, monthly_target_hours AS \"monthlyTargetHours\" "
                    "FROM philco.practice_areas ORDER BY id"
                ).fetchall()
                billing_rates = cur.execute(
                    "SELECT id, practice_area_id AS \"practiceAreaId\", seniority, "
                    "role_title AS \"roleTitle\", hourly_rate_usd AS \"hourlyRateUsd\" "
                    "FROM philco.billing_rates ORDER BY id"
                ).fetchall()
                clients = cur.execute(
                    "SELECT id, name, industry, lead_partner AS \"leadPartner\", office, status, "
                    "retainer_usd AS \"retainerUsd\", billed_ytd_usd AS \"billedYtdUsd\" "
                    "FROM philco.clients ORDER BY id LIMIT 50"
                ).fetchall()
                matters = cur.execute(
                    "SELECT m.id, m.client_id AS \"clientId\", c.name AS \"clientName\", "
                    "m.practice_area_id AS \"practiceAreaId\", m.name, m.lead, m.office, "
                    "m.open_date::text AS \"openDate\", m.status, "
                    "m.budget_cap_usd AS \"budgetCapUsd\", m.wip_usd AS \"wipUsd\" "
                    "FROM philco.matters m JOIN philco.clients c ON c.id = m.client_id "
                    "ORDER BY m.wip_usd DESC, m.id LIMIT 50"
                ).fetchall()
                totals["clients"] = int(cur.execute("SELECT count(*) AS c FROM philco.clients").fetchone()["c"])
                totals["matters"] = int(cur.execute("SELECT count(*) AS c FROM philco.matters").fetchone()["c"])
            elif role == "hr":
                clients = cur.execute(
                    "SELECT id, name, industry, lead_partner AS \"leadPartner\", office, status "
                    "FROM philco.clients ORDER BY id LIMIT 50"
                ).fetchall()
                totals["clients"] = int(cur.execute("SELECT count(id) AS c FROM philco.clients").fetchone()["c"])

            messages = cur.execute(
                "SELECT id, sender, sender_title AS \"roleTitle\", subject, channel, "
                "sent_at::text AS \"sentAt\", unread, thread, task_id AS \"taskId\" "
                "FROM philco.messages ORDER BY sent_at DESC, id LIMIT 20"
            ).fetchall()
            handbook = cur.execute(
                "SELECT id, category, title, summary, read_time_min AS \"readTime\", steps "
                "FROM philco.handbook ORDER BY id"
            ).fetchall()
            faqs = cur.execute(
                "SELECT id, question AS q, answer AS a FROM philco.faqs ORDER BY id"
            ).fetchall()
            totals["messages"] = int(cur.execute("SELECT count(id) AS c FROM philco.messages").fetchone()["c"])
            totals["tasks"] = int(cur.execute("SELECT count(id) AS c FROM philco.tasks").fetchone()["c"])

    return {
        "metadata": {
            "name": "Philco Legal Operations",
            "version": rel["generator_version"] if rel else "philco-workflow-corpus-v1",
            "asOf": str(rel["as_of"]) if rel else "2025-12-31",
            "totals": totals,
        },
        "practice_areas": practice_areas,
        "billing_rates": billing_rates,
        "clients": clients,
        "matters": matters,
        "messages": messages,
        "handbook": handbook,
        "faqs": faqs,
    }


@router.get("/billing/summary")
def billing_summary(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    _require_roles(user, {"manager"}, "billing/summary")
    with scoped("manager") as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(
                "SELECT to_char(date_trunc('month', billed_date), 'YYYY-MM') AS month, "
                "count(*) AS invoice_count, "
                "sum(billed_hours)::float AS billed_hours, "
                "sum(amount_billed_usd)::float AS billed_usd, "
                "coalesce(sum(amount_billed_usd) FILTER (WHERE status = 'paid'), 0)::float AS paid_usd, "
                "coalesce(sum(amount_billed_usd) FILTER (WHERE status <> 'paid'), 0)::float AS outstanding_usd "
                "FROM philco.invoices GROUP BY 1 ORDER BY 1"
            ).fetchall()
    return {"months": rows}


@router.get("/audit")
def get_audit(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: dict[str, Any] = Depends(require_user),
) -> list[dict[str, Any]]:
    _require_roles(user, {"manager"}, "audit")
    return list_audit_entries(limit=limit, offset=offset)


@router.post("/audit")
async def post_audit(
    request: Request,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    raw_body = await request.body()
    if len(raw_body) > MAX_AUDIT_POST_BYTES:
        raise HTTPException(status_code=413, detail="Audit payload exceeds 4 KB limit.")
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON audit payload.")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Audit payload must be a JSON object.")

    raw_action = str(data.get("action") or data.get("query") or "client_event").strip()
    if not raw_action or len(raw_action) > 110:
        raise HTTPException(status_code=400, detail="Audit action must be 1-110 characters.")
    if raw_action.lower().startswith(RESERVED_AUDIT_PREFIXES):
        raise HTTPException(status_code=400, detail="Audit action uses a reserved system prefix.")
    action = raw_action if raw_action.startswith("client:") else f"client:{raw_action}"
    target = data.get("target")
    if target is not None:
        target = str(target)[:200]
    detail = data.get("detail")
    if detail is None:
        detail = {}
    elif not isinstance(detail, dict):
        raise HTTPException(status_code=400, detail="Audit detail must be a JSON object.")

    # Actor, role and time always come from the verified session, never from body.
    recorded = await asyncio.to_thread(
        record_audit,
        action,
        outcome="allow",
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        target=target,
        detail=detail,
    )
    if recorded is None:
        raise HTTPException(status_code=500, detail="Internal error")
    return recorded


@router.delete("/audit")
def delete_audit(user: dict[str, Any] = Depends(require_user)) -> Response:
    record_audit(
        "audit_delete",
        outcome="deny",
        actor_user_id=user["id"],
        actor_email=user["email"],
        actor_role=user["role"],
        target="audit",
        detail={"reason": "append_only"},
    )
    raise HTTPException(status_code=403, detail="Audit log is append-only")


@router.post("/copilot/query")
async def copilot_query(
    body: CopilotQueryRequest,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    if not body.query or not body.query.strip():
        raise HTTPException(status_code=400, detail="Query text is required.")
    return await run_philco_copilot(body.query, user)
