"""Philco PostgreSQL domain routes (RLS-scoped)."""
from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request

from ..db.client import get_connection, rows_to_dicts
from ..policy.pep import authorize_request

router = APIRouter(prefix="/api/philco", tags=["philco"])


@router.get("/tasks")
def philco_tasks(
    request: Request,
    team: str | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "tasks", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        clauses: list[str] = []
        params: list[object] = []
        if team:
            clauses.append("team = %s")
            params.append(team)
        if status:
            clauses.append("status = %s")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = rows_to_dicts(
            conn.execute(
                f"SELECT id, team, matter_id, title, practice, status, owner, assignee, reviewer, "
                f"office, created_at::text AS created_at, due::text AS due, hours_logged, hourly_rate_usd, summary "
                f"FROM philco.tasks {where} ORDER BY due ASC, id ASC LIMIT %s",
                params,
            ).fetchall()
        )
        return {"tasks": rows}
    finally:
        conn.close()


@router.get("/clients")
def philco_clients(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "clients", "read")
    if err or not session:
        return err
    role = session["role"]
    cols = (
        "id, name, industry, lead_partner, office, status, retainer_usd, billed_ytd_usd"
        if role == "manager"
        else "id, name, industry, lead_partner, office, status"
    )
    conn = get_connection(role=role)
    try:
        rows = rows_to_dicts(
            conn.execute(f"SELECT {cols} FROM philco.clients ORDER BY id ASC LIMIT %s", (limit,)).fetchall()
        )
        return {"clients": rows}
    finally:
        conn.close()


@router.get("/matters")
def philco_matters(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "matters", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT m.id, m.client_id, c.name AS client_name, m.practice_area_id, m.name, "
                "m.lead, m.office, m.open_date::text AS open_date, m.status, m.budget_cap_usd, m.wip_usd "
                "FROM philco.matters m JOIN philco.clients c ON c.id = m.client_id "
                "ORDER BY m.wip_usd DESC, m.id ASC LIMIT %s",
                (limit,),
            ).fetchall()
        )
        return {"matters": rows}
    finally:
        conn.close()


@router.get("/invoices")
def philco_invoices(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "invoices", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT id, matter_id, client_id, billed_date::text AS billed_date, billed_hours, "
                "amount_billed_usd, status, due_date::text AS due_date, paid_date::text AS paid_date "
                "FROM philco.invoices ORDER BY billed_date DESC, id ASC LIMIT %s",
                (limit,),
            ).fetchall()
        )
        return {"invoices": rows}
    finally:
        conn.close()


@router.get("/practice-areas")
def philco_practice_areas(
    request: Request,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "practice_areas", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT id, name, description, billing_model, headcount, monthly_target_hours "
                "FROM philco.practice_areas ORDER BY id ASC"
            ).fetchall()
        )
        return {"practice_areas": rows}
    finally:
        conn.close()


@router.get("/billing-rates")
def philco_billing_rates(
    request: Request,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "billing_rates", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT id, practice_area_id, seniority, role_title, hourly_rate_usd "
                "FROM philco.billing_rates ORDER BY hourly_rate_usd DESC, id ASC"
            ).fetchall()
        )
        return {"billing_rates": rows}
    finally:
        conn.close()


@router.get("/messages")
def philco_messages(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "messages", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT id, sender, sender_title, subject, channel, sent_at::text AS sent_at, "
                "unread, thread, visible_to, task_id "
                "FROM philco.messages ORDER BY sent_at DESC, id ASC LIMIT %s",
                (limit,),
            ).fetchall()
        )
        return {"messages": rows}
    finally:
        conn.close()


@router.get("/handbook")
def philco_handbook(
    request: Request,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "handbook", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute(
                "SELECT id, category, title, summary, read_time_min, steps, visible_to "
                "FROM philco.handbook ORDER BY id ASC"
            ).fetchall()
        )
        return {"handbook": rows}
    finally:
        conn.close()


@router.get("/faqs")
def philco_faqs(
    request: Request,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "faqs", "read")
    if err or not session:
        return err
    conn = get_connection(role=session["role"])
    try:
        rows = rows_to_dicts(
            conn.execute("SELECT id, question, answer FROM philco.faqs ORDER BY id ASC").fetchall()
        )
        return {"faqs": rows}
    finally:
        conn.close()
