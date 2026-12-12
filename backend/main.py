"""Full Python FastAPI Backend for CommerceCRM × Copilot-RAG."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .audit.logger import list_recent_audit_logs
from .crm.repositories import (
    get_dashboard_summary,
    get_deal_by_id,
    list_accounts,
    list_activities,
    list_contacts,
    list_custom_attributes,
    list_deals,
    list_leads,
    list_pipelines,
    list_products,
    list_quotes,
    mask_account,
    mask_activity,
    mask_contact,
    mask_lead,
    mask_product,
)
from .db.client import get_connection, row_to_dict
from .query.pipeline import enforce_rag_ask
from .policy.pdp import (
    get_role_matrix,
    get_session_secret,
    is_demo_switch_allowed,
)
from .security.pdp import generate_captcha_challenge
from .security.pep import (
    SESSION_COOKIE_NAME,
    enforce_crm_access,
    enforce_rag_search,
    enforce_sql_query,
    extract_session,
    get_health_status,
    verify_role_credentials,
)


def _get_allowed_origins() -> list[str]:
    raw = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip() and o.strip() != "*"]
    return origins or ["http://localhost:3000"]


app = FastAPI(
    title="CommerceCRM × Copilot-RAG Python Backend",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.on_event("startup")
def _validate_startup_config() -> None:
    get_session_secret()


def _get_session(request: Request, authorization: str | None) -> dict[str, Any] | None:
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    return extract_session(authorization=authorization, cookie_token=cookie_token)


def _authorize(
    request: Request,
    authorization: str | None,
    resource: str,
    action: str,
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    session = _get_session(request, authorization)
    if not session:
        return None, JSONResponse({"error": "Missing RBAC session. Please sign in."}, status_code=401)
    denied = enforce_crm_access(session, resource, action)
    if denied is not None:
        return None, denied
    return session, None


# ---------------------------------------------------------------------------
# 1. Health, Auth & RBAC Control Plane (from copilot-rag-)
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    return await get_health_status()


@app.get("/api/auth/captcha")
def auth_captcha():
    return generate_captcha_challenge()


@app.post("/api/auth/verify")
async def auth_verify(request: Request):
    try:
        body = await request.json()
        result = verify_role_credentials(
            role=str(body.get("role") or ""),
            operator_id=str(body.get("operator_id") or ""),
            pin=str(body.get("pin") or ""),
            captcha_input=str(body.get("captcha_input") or ""),
            captcha_token=str(body.get("captcha_token") or ""),
            quick_switch=bool(body.get("quick_switch", False)),
        )
        if not result.get("verified") or not result.get("session_token"):
            status_code = int(result.pop("status_code", 401))
            return JSONResponse(result, status_code=status_code)

        resp = JSONResponse(result)
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=result["session_token"],
            httponly=True,
            samesite="lax",
            path="/",
            max_age=3600 * 8,
        )
        return resp
    except Exception as exc:
        return JSONResponse({"verified": False, "reason": str(exc)}, status_code=400)


@app.delete("/api/auth/verify")
def auth_signout():
    resp = JSONResponse({"signedOut": True})
    resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/", httponly=True, samesite="lax")
    return resp


@app.get("/api/auth/session")
def auth_session(request: Request, authorization: str | None = Header(default=None)):
    session = _get_session(request, authorization)
    allow_demo_switch = is_demo_switch_allowed()
    if not session:
        return JSONResponse({"authenticated": False, "allow_demo_switch": allow_demo_switch}, status_code=401)
    return {"authenticated": True, "session": session, "allow_demo_switch": allow_demo_switch}


@app.get("/api/rbac/matrix")
def rbac_matrix(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "rbac_matrix", "read")
    if err:
        return err
    return get_role_matrix()


@app.get("/api/rbac/audit-logs")
def rbac_audit_logs(
    request: Request,
    limit: int = Query(default=60, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    _, err = _authorize(request, authorization, "audit_logs", "read")
    if err:
        return err
    return {"allowed": True, "logs": list_recent_audit_logs(limit)}


# ---------------------------------------------------------------------------
# 2. Copilot RAG & Projected SQL Endpoints
# ---------------------------------------------------------------------------
@app.post("/api/copilot/ask")
async def copilot_ask(request: Request, authorization: str | None = Header(default=None)):
    session = _get_session(request, authorization)
    if not session:
        return JSONResponse({"error": "Missing RBAC session. Please sign in."}, status_code=401)

    body = await request.json()
    question = str(body.get("question") or "").strip()
    if not question:
        return JSONResponse({"error": "Question is required"}, status_code=400)

    raw_hist = body.get("history")
    history = []
    if isinstance(raw_hist, list):
        for item in raw_hist[-6:]:
            if isinstance(item, dict) and item.get("sender") in ("user", "assistant") and isinstance(item.get("text"), str):
                history.append({"sender": item["sender"], "text": item["text"]})

    return await enforce_rag_ask(
        role=session["role"],
        question=question,
        doc_type=str(body["doc_type"]) if body.get("doc_type") else None,
        top_k=int(body.get("top_k") or 5),
        operator_id=session["operator_id"],
        history=history,
    )


@app.post("/api/rag/search")
async def rag_search(request: Request, authorization: str | None = Header(default=None)):
    session = _get_session(request, authorization)
    if not session:
        return JSONResponse({"error": "Missing RBAC session. Please sign in."}, status_code=401)

    body = await request.json()
    query = str(body.get("query") or "").strip()
    if not query:
        return JSONResponse({"error": "Query is required"}, status_code=400)

    return await enforce_rag_search(
        role=session["role"],
        query=query,
        top_k=int(body.get("top_k") or 6),
        doc_type=str(body["doc_type"]) if body.get("doc_type") else None,
        operator_id=session["operator_id"],
    )


@app.post("/api/rag/reindex")
async def rag_reindex(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "rag_reindex", "execute")
    if err:
        return err
    from .vectorstore.sqlite_store import index_rag_chunks

    body = await request.json() if request.headers.get("content-length") else {}
    return index_rag_chunks(force=bool(body.get("force", False)))


@app.post("/api/copilot/sql")
async def copilot_sql(request: Request, authorization: str | None = Header(default=None)):
    session = _get_session(request, authorization)
    if not session:
        return JSONResponse({"error": "Missing RBAC session. Please sign in."}, status_code=401)

    body = await request.json()
    query_id = str(body.get("query_id") or "").strip()
    if not query_id:
        return JSONResponse({"error": "query_id is required"}, status_code=400)

    limit = int(body["limit"]) if body.get("limit") else None
    return enforce_sql_query(session["role"], query_id, limit=limit, operator_id=session["operator_id"])


# ---------------------------------------------------------------------------
# 3. Dashboard & Search
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def dashboard(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "dashboard", "read")
    if err:
        return err
    return get_dashboard_summary(session["role"])


@app.get("/api/search")
def global_search(
    request: Request,
    q: str = Query(default=""),
    authorization: str | None = Header(default=None),
):
    session, err = _authorize(request, authorization, "search", "read")
    if err:
        return err
    role = session["role"]
    q_clean = q.strip()
    if not q_clean:
        return {"deals": [], "leads": [], "contacts": [], "accounts": []}
    return {
        "deals": list_deals(search=q_clean, role=role)[:6],
        "leads": list_leads(search=q_clean, role=role)[:6],
        "contacts": list_contacts(search=q_clean, role=role)[:6],
        "accounts": list_accounts(search=q_clean, role=role)[:6],
    }


# ---------------------------------------------------------------------------
# 4. CRM Deals & Pipelines
# ---------------------------------------------------------------------------
@app.get("/api/deals")
def deals_list(
    request: Request,
    pipelineId: int | None = None,
    stageId: int | None = None,
    search: str | None = None,
    owner: str | None = None,
    authorization: str | None = Header(default=None),
):
    session, err = _authorize(request, authorization, "deals", "read")
    if err:
        return err
    return {
        "deals": list_deals(
            pipeline_id=pipelineId, stage_id=stageId, search=search, owner=owner, role=session["role"]
        )
    }


@app.post("/api/deals")
async def deals_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "deals", "create")
    if err:
        return err
    role = session["role"]

    body = await request.json()
    if not body.get("title"):
        return JSONResponse({"error": "Deal title is required"}, status_code=400)

    conn = get_connection()
    try:
        pipeline_id = int(body.get("pipeline_id") or 0)
        if not pipeline_id:
            row = conn.execute("SELECT id FROM pipelines ORDER BY is_default DESC, id ASC LIMIT 1").fetchone()
            pipeline_id = int(row["id"])

        stage_id = int(body.get("stage_id") or 0)
        probability = int(body["probability"]) if body.get("probability") is not None else None
        if not stage_id:
            st = conn.execute(
                "SELECT id, probability FROM pipeline_stages WHERE pipeline_id = ? ORDER BY sort_order ASC LIMIT 1",
                (pipeline_id,),
            ).fetchone()
            stage_id = int(st["id"])
            if probability is None:
                probability = int(st["probability"])
        elif probability is None:
            st = conn.execute("SELECT probability FROM pipeline_stages WHERE id = ?", (stage_id,)).fetchone()
            probability = int(st["probability"]) if st else 10

        cf = body.get("custom_fields")
        custom_fields = cf if isinstance(cf, str) else json.dumps(cf if cf is not None else {})
        contact_id = int(body["contact_id"]) if body.get("contact_id") else None
        account_id = int(body["account_id"]) if body.get("account_id") else None
        owner_name = str(body.get("owner_name") or "Alex Morgan")

        cur = conn.execute(
            """
            INSERT INTO deals (
              title, pipeline_id, stage_id, value, currency, probability,
              expected_close_date, lead_source, contact_id, account_id,
              owner_name, description, custom_fields
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(body["title"]),
                pipeline_id,
                stage_id,
                float(body.get("value") or 0),
                str(body.get("currency") or "USD"),
                probability,
                str(body.get("expected_close_date") or ""),
                str(body.get("lead_source") or "Inbound"),
                contact_id,
                account_id,
                owner_name,
                str(body.get("description") or ""),
                custom_fields,
            ),
        )
        deal_id = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO activities (type, title, description, is_done, deal_id, contact_id, account_id, owner_name) "
            "VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            ("Note", "Deal created", f'Deal "{body["title"]}" added to pipeline.', deal_id, contact_id, account_id, owner_name),
        )
        conn.commit()
    finally:
        conn.close()

    return JSONResponse({"deal": get_deal_by_id(deal_id, role)}, status_code=201)


@app.get("/api/deals/{deal_id}")
def deal_detail(deal_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "deals", "read")
    if err:
        return err
    role = session["role"]
    deal = get_deal_by_id(deal_id, role)
    if not deal:
        return JSONResponse({"error": "Deal not found"}, status_code=404)
    quotes = [] if role == "intern" else list_quotes(deal_id)
    return {"deal": deal, "activities": list_activities(deal_id=deal_id, role=role), "quotes": quotes}


@app.patch("/api/deals/{deal_id}")
async def deal_update(deal_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "deals", "update")
    if err:
        return err
    role = session["role"]

    existing = get_deal_by_id(deal_id, role)
    if not existing:
        return JSONResponse({"error": "Deal not found"}, status_code=404)

    body = await request.json()
    next_stage_id = int(body["stage_id"]) if body.get("stage_id") is not None else existing["stage_id"]
    next_prob = int(body["probability"]) if body.get("probability") is not None else existing["probability"]
    stage_entered_at = existing["stage_entered_at"]
    stage_changed = next_stage_id != existing["stage_id"]
    new_stage_name = existing["stage_name"]

    conn = get_connection()
    try:
        if stage_changed:
            st = conn.execute("SELECT id, name, probability FROM pipeline_stages WHERE id = ?", (next_stage_id,)).fetchone()
            if not st:
                return JSONResponse({"error": "Invalid stage_id"}, status_code=400)
            new_stage_name = st["name"]
            if body.get("probability") is None:
                next_prob = int(st["probability"])
            stage_entered_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        cf = body.get("custom_fields")
        custom_fields = (
            (cf if isinstance(cf, str) else json.dumps(cf)) if cf is not None else existing["custom_fields"]
        )

        contact_val = (
            (int(body["contact_id"]) if body.get("contact_id") else None)
            if "contact_id" in body
            else existing["contact_id"]
        )
        account_val = (
            (int(body["account_id"]) if body.get("account_id") else None)
            if "account_id" in body
            else existing["account_id"]
        )

        conn.execute(
            """
            UPDATE deals SET
              title = ?, pipeline_id = ?, stage_id = ?, value = ?, probability = ?,
              expected_close_date = ?, lead_source = ?, contact_id = ?, account_id = ?,
              owner_name = ?, description = ?, lost_reason = ?, custom_fields = ?,
              stage_entered_at = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                str(body["title"]) if body.get("title") is not None else existing["title"],
                int(body["pipeline_id"]) if body.get("pipeline_id") is not None else existing["pipeline_id"],
                next_stage_id,
                float(body["value"]) if body.get("value") is not None else existing["value"],
                next_prob,
                str(body["expected_close_date"]) if body.get("expected_close_date") is not None else existing["expected_close_date"],
                str(body["lead_source"]) if body.get("lead_source") is not None else existing["lead_source"],
                contact_val,
                account_val,
                str(body["owner_name"]) if body.get("owner_name") is not None else existing["owner_name"],
                str(body["description"]) if body.get("description") is not None else existing["description"],
                str(body["lost_reason"]) if body.get("lost_reason") is not None else existing["lost_reason"],
                custom_fields,
                stage_entered_at,
                deal_id,
            ),
        )

        if stage_changed:
            reason_suffix = f" Reason: {body['lost_reason']}" if body.get("lost_reason") else ""
            conn.execute(
                "INSERT INTO activities (type, title, description, is_done, deal_id, contact_id, account_id, owner_name) "
                "VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    "StageChange",
                    f"Moved to {new_stage_name}",
                    f"Stage changed from {existing['stage_name']} to {new_stage_name}.{reason_suffix}",
                    deal_id,
                    existing["contact_id"],
                    existing["account_id"],
                    body.get("owner_name") or existing["owner_name"],
                ),
            )
        conn.commit()
    finally:
        conn.close()

    return {"deal": get_deal_by_id(deal_id, role)}


@app.delete("/api/deals/{deal_id}")
def deal_delete(deal_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "deals", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@app.get("/api/pipelines")
def pipelines_get(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "pipelines", "read")
    if err:
        return err
    return {"pipelines": list_pipelines()}


@app.post("/api/pipelines")
async def pipelines_post(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "pipelines", "create")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        if body.get("action") == "add_stage":
            pid = body.get("pipeline_id")
            name = body.get("name")
            if not pid or not name:
                return JSONResponse({"error": "pipeline_id and name required"}, status_code=400)
            m = conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS m FROM pipeline_stages WHERE pipeline_id = ?", (int(pid),)
            ).fetchone()["m"]
            code = "".join(ch if ch.isalnum() else "-" for ch in str(name).lower()).strip("-")
            cur = conn.execute(
                "INSERT INTO pipeline_stages (pipeline_id, name, code, probability, sort_order, color, is_won, is_lost) "
                "VALUES (?, ?, ?, ?, ?, ?, 0, 0)",
                (int(pid), str(name), code, int(body.get("probability", 30)), int(m) + 1, str(body.get("color", "#3b82f6"))),
            )
            conn.commit()
            return JSONResponse({"id": int(cur.lastrowid), "pipelines": list_pipelines()}, status_code=201)

        name = body.get("name")
        if not name:
            return JSONResponse({"error": "Pipeline name required"}, status_code=400)
        cur = conn.execute(
            "INSERT INTO pipelines (name, is_default, rotting_days) VALUES (?, 0, ?)",
            (str(name), int(body.get("rotting_days", 14))),
        )
        pid = int(cur.lastrowid)
        defaults = [
            (pid, "New", "new", 10, 1, "#6366f1", 0, 0),
            (pid, "Qualified", "qualified", 40, 2, "#0ea5e9", 0, 0),
            (pid, "Proposal", "proposal", 70, 3, "#f59e0b", 0, 0),
            (pid, "Won", "won", 100, 4, "#10b981", 1, 0),
            (pid, "Lost", "lost", 0, 5, "#ef4444", 0, 1),
        ]
        conn.executemany(
            "INSERT INTO pipeline_stages (pipeline_id, name, code, probability, sort_order, color, is_won, is_lost) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            defaults,
        )
        conn.commit()
        return JSONResponse({"id": pid, "pipelines": list_pipelines()}, status_code=201)
    finally:
        conn.close()


@app.patch("/api/pipelines")
async def pipelines_patch(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "pipelines", "update")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        if body.get("stage_id"):
            conn.execute(
                "UPDATE pipeline_stages SET name = COALESCE(?, name), probability = COALESCE(?, probability), "
                "color = COALESCE(?, color) WHERE id = ?",
                (body.get("name"), body.get("probability"), body.get("color"), int(body["stage_id"])),
            )
        elif body.get("pipeline_id"):
            conn.execute(
                "UPDATE pipelines SET name = COALESCE(?, name), rotting_days = COALESCE(?, rotting_days) WHERE id = ?",
                (body.get("name"), body.get("rotting_days"), int(body["pipeline_id"])),
            )
        conn.commit()
    finally:
        conn.close()
    return {"pipelines": list_pipelines()}


# ---------------------------------------------------------------------------
# 5. CRM Leads & Conversion
# ---------------------------------------------------------------------------
@app.get("/api/leads")
def leads_get(
    request: Request,
    status: str | None = None,
    search: str | None = None,
    authorization: str | None = Header(default=None),
):
    session, err = _authorize(request, authorization, "leads", "read")
    if err:
        return err
    return {"leads": list_leads(status=status, search=search, role=session["role"])}


@app.post("/api/leads")
async def leads_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "leads", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("title") or not body.get("first_name"):
        return JSONResponse({"error": "Title and first name are required"}, status_code=400)

    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO leads (
              title, first_name, last_name, email, phone, company, job_title,
              source, status, score, estimated_value, owner_name, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(body["title"]),
                str(body["first_name"]),
                str(body.get("last_name") or ""),
                str(body.get("email") or ""),
                str(body.get("phone") or ""),
                str(body.get("company") or ""),
                str(body.get("job_title") or ""),
                str(body.get("source") or "Website"),
                str(body.get("status") or "New"),
                int(body.get("score") if body.get("score") is not None else 50),
                float(body.get("estimated_value") or 0),
                str(body.get("owner_name") or "Alex Morgan"),
                str(body.get("notes") or ""),
            ),
        )
        conn.commit()
        lead = row_to_dict(conn.execute("SELECT * FROM leads WHERE id = ?", (int(cur.lastrowid),)).fetchone())
    finally:
        conn.close()
    return JSONResponse({"lead": mask_lead(lead, session["role"])}, status_code=201)


@app.patch("/api/leads/{lead_id}")
async def lead_update(lead_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "leads", "update")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        existing = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        if not existing:
            return JSONResponse({"error": "Lead not found"}, status_code=404)
        conn.execute(
            """
            UPDATE leads SET
              title = COALESCE(?, title), first_name = COALESCE(?, first_name),
              last_name = COALESCE(?, last_name), email = COALESCE(?, email),
              phone = COALESCE(?, phone), company = COALESCE(?, company),
              job_title = COALESCE(?, job_title), source = COALESCE(?, source),
              status = COALESCE(?, status), score = COALESCE(?, score),
              estimated_value = COALESCE(?, estimated_value), owner_name = COALESCE(?, owner_name),
              notes = COALESCE(?, notes), updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                body.get("title"),
                body.get("first_name"),
                body.get("last_name"),
                body.get("email"),
                body.get("phone"),
                body.get("company"),
                body.get("job_title"),
                body.get("source"),
                body.get("status"),
                int(body["score"]) if body.get("score") is not None else None,
                float(body["estimated_value"]) if body.get("estimated_value") is not None else None,
                body.get("owner_name"),
                body.get("notes"),
                lead_id,
            ),
        )
        conn.commit()
        lead = row_to_dict(conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone())
    finally:
        conn.close()
    return {"lead": mask_lead(lead, session["role"])}


@app.delete("/api/leads/{lead_id}")
def lead_delete(lead_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "leads", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@app.post("/api/leads/{lead_id}/convert")
async def lead_convert(lead_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "leads", "convert")
    if err:
        return err
    conn = get_connection()
    try:
        lead = row_to_dict(conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone())
        if not lead:
            return JSONResponse({"error": "Lead not found"}, status_code=404)
        if lead.get("status") == "Converted" and lead.get("converted_deal_id"):
            return JSONResponse(
                {"error": "Lead already converted", "dealId": lead["converted_deal_id"]},
                status_code=409,
            )

        try:
            body = await request.json()
        except Exception:
            body = {}

        account_id: int | None = None
        if lead.get("company"):
            acc = conn.execute("SELECT id FROM accounts WHERE LOWER(name) = LOWER(?) LIMIT 1", (lead["company"],)).fetchone()
            if acc:
                account_id = int(acc["id"])
            else:
                acc_cur = conn.execute(
                    "INSERT INTO accounts (name, phone, owner_name) VALUES (?, ?, ?)",
                    (lead["company"], lead.get("phone") or "", lead.get("owner_name") or "Alex Morgan"),
                )
                account_id = int(acc_cur.lastrowid)

        contact_id: int | None = None
        if lead.get("email"):
            c = conn.execute("SELECT id FROM contacts WHERE LOWER(email) = LOWER(?) LIMIT 1", (lead["email"],)).fetchone()
            if c:
                contact_id = int(c["id"])
        if not contact_id:
            c_cur = conn.execute(
                "INSERT INTO contacts (first_name, last_name, email, phone, job_title, account_id, lead_source, owner_name) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    lead["first_name"],
                    lead.get("last_name") or "",
                    lead.get("email") or "",
                    lead.get("phone") or "",
                    lead.get("job_title") or "",
                    account_id,
                    lead.get("source") or "Website",
                    lead.get("owner_name") or "Alex Morgan",
                ),
            )
            contact_id = int(c_cur.lastrowid)

        pipeline_id = int(body.get("pipeline_id") or 0)
        if not pipeline_id:
            pipeline_id = int(conn.execute("SELECT id FROM pipelines ORDER BY is_default DESC, id ASC LIMIT 1").fetchone()["id"])

        stage_id = int(body.get("stage_id") or 0)
        if not stage_id:
            st = conn.execute(
                "SELECT id, probability FROM pipeline_stages WHERE pipeline_id = ? ORDER BY sort_order ASC LIMIT 1",
                (pipeline_id,),
            ).fetchone()
            stage_id = int(st["id"])
            probability = int(st["probability"])
        else:
            st = conn.execute("SELECT probability FROM pipeline_stages WHERE id = ?", (stage_id,)).fetchone()
            probability = int(st["probability"]) if st else 10

        expected_close = body.get("expected_close_date") or (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
        deal_title = body.get("deal_title") or lead["title"]
        deal_value = float(body["value"]) if body.get("value") is not None else float(lead.get("estimated_value") or 0)

        d_cur = conn.execute(
            """
            INSERT INTO deals (
              title, pipeline_id, stage_id, value, currency, probability,
              expected_close_date, lead_source, contact_id, account_id, owner_name, description
            ) VALUES (?, ?, ?, ?, 'USD', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                deal_title,
                pipeline_id,
                stage_id,
                deal_value,
                probability,
                expected_close,
                lead.get("source") or "Website",
                contact_id,
                account_id,
                lead.get("owner_name") or "Alex Morgan",
                lead.get("notes") or "",
            ),
        )
        deal_id = int(d_cur.lastrowid)

        conn.execute(
            "UPDATE leads SET status = 'Converted', converted_deal_id = ?, updated_at = datetime('now') WHERE id = ?",
            (deal_id, lead_id),
        )
        conn.execute(
            "UPDATE activities SET deal_id = ?, contact_id = COALESCE(contact_id, ?), account_id = COALESCE(account_id, ?) WHERE lead_id = ?",
            (deal_id, contact_id, account_id, lead_id),
        )
        conn.execute(
            "INSERT INTO activities (type, title, description, is_done, deal_id, contact_id, account_id, owner_name) "
            "VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            (
                "Note",
                "Lead converted to Deal",
                f'Converted lead "{lead["first_name"]} {lead.get("last_name", "")}" ({lead.get("company") or "Individual"}) into active deal.',
                deal_id,
                contact_id,
                account_id,
                lead.get("owner_name") or "Alex Morgan",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return JSONResponse(
        {"deal": get_deal_by_id(deal_id, role=session["role"]), "contactId": contact_id, "accountId": account_id},
        status_code=201,
    )


# ---------------------------------------------------------------------------
# 6. Contacts, Accounts, Activities, Products, Quotes, Attributes
# ---------------------------------------------------------------------------
@app.get("/api/contacts")
def contacts_get(request: Request, search: str | None = None, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "contacts", "read")
    if err:
        return err
    return {"contacts": list_contacts(search=search, role=session["role"])}


@app.post("/api/contacts")
async def contacts_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "contacts", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("first_name"):
        return JSONResponse({"error": "First name is required"}, status_code=400)
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO contacts (first_name, last_name, email, phone, job_title, account_id, lead_source, city, owner_name) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(body["first_name"]),
                str(body.get("last_name") or ""),
                str(body.get("email") or ""),
                str(body.get("phone") or ""),
                str(body.get("job_title") or ""),
                int(body["account_id"]) if body.get("account_id") else None,
                str(body.get("lead_source") or "Website"),
                str(body.get("city") or ""),
                str(body.get("owner_name") or "Alex Morgan"),
            ),
        )
        conn.commit()
        contact = row_to_dict(
            conn.execute(
                "SELECT c.*, a.name AS account_name FROM contacts c LEFT JOIN accounts a ON a.id = c.account_id WHERE c.id = ?",
                (int(cur.lastrowid),),
            ).fetchone()
        )
    finally:
        conn.close()
    return JSONResponse({"contact": mask_contact(contact, session["role"])}, status_code=201)


@app.patch("/api/contacts/{contact_id}")
async def contact_update(contact_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "contacts", "update")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE contacts SET
              first_name = COALESCE(?, first_name), last_name = COALESCE(?, last_name),
              email = COALESCE(?, email), phone = COALESCE(?, phone),
              job_title = COALESCE(?, job_title), account_id = COALESCE(?, account_id),
              lead_source = COALESCE(?, lead_source), city = COALESCE(?, city),
              owner_name = COALESCE(?, owner_name)
            WHERE id = ?
            """,
            (
                body.get("first_name"),
                body.get("last_name"),
                body.get("email"),
                body.get("phone"),
                body.get("job_title"),
                int(body["account_id"]) if body.get("account_id") else None,
                body.get("lead_source"),
                body.get("city"),
                body.get("owner_name"),
                contact_id,
            ),
        )
        conn.commit()
        contact = row_to_dict(
            conn.execute(
                "SELECT c.*, a.name AS account_name FROM contacts c LEFT JOIN accounts a ON a.id = c.account_id WHERE c.id = ?",
                (contact_id,),
            ).fetchone()
        )
    finally:
        conn.close()
    return {"contact": mask_contact(contact, session["role"])}


@app.delete("/api/contacts/{contact_id}")
def contact_delete(contact_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "contacts", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@app.get("/api/accounts")
def accounts_get(request: Request, search: str | None = None, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "accounts", "read")
    if err:
        return err
    return {"accounts": list_accounts(search=search, role=session["role"])}


@app.post("/api/accounts")
async def accounts_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "accounts", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("name"):
        return JSONResponse({"error": "Account name is required"}, status_code=400)
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO accounts (name, industry, website, phone, city, country, annual_revenue, employees, owner_name) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(body["name"]),
                str(body.get("industry") or ""),
                str(body.get("website") or ""),
                str(body.get("phone") or ""),
                str(body.get("city") or ""),
                str(body.get("country") or ""),
                float(body.get("annual_revenue") or 0),
                int(body.get("employees") or 0),
                str(body.get("owner_name") or "Alex Morgan"),
            ),
        )
        conn.commit()
        account = row_to_dict(conn.execute("SELECT * FROM accounts WHERE id = ?", (int(cur.lastrowid),)).fetchone())
    finally:
        conn.close()
    return JSONResponse({"account": mask_account(account, session["role"])}, status_code=201)


@app.delete("/api/accounts/{account_id}")
def account_delete(account_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "accounts", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@app.get("/api/activities")
def activities_get(
    request: Request,
    dealId: int | None = None,
    leadId: int | None = None,
    type: str | None = None,
    onlyOpen: bool = False,
    authorization: str | None = Header(default=None),
):
    session, err = _authorize(request, authorization, "activities", "read")
    if err:
        return err
    return {
        "activities": list_activities(
            deal_id=dealId, lead_id=leadId, act_type=type, only_open=onlyOpen, role=session["role"]
        )
    }


@app.post("/api/activities")
async def activities_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "activities", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("title"):
        return JSONResponse({"error": "Activity title is required"}, status_code=400)
    act_type = str(body.get("type") or "Task")
    is_done = 1 if act_type in ("Note", "Email") else int(body.get("is_done") or 0)
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO activities (
              type, title, description, due_at, is_done, priority,
              deal_id, lead_id, contact_id, account_id, owner_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                act_type,
                str(body["title"]),
                str(body.get("description") or ""),
                str(body["due_at"]) if body.get("due_at") else None,
                is_done,
                str(body.get("priority") or "Medium"),
                int(body["deal_id"]) if body.get("deal_id") else None,
                int(body["lead_id"]) if body.get("lead_id") else None,
                int(body["contact_id"]) if body.get("contact_id") else None,
                int(body["account_id"]) if body.get("account_id") else None,
                str(body.get("owner_name") or "Alex Morgan"),
            ),
        )
        conn.commit()
        activity = row_to_dict(conn.execute("SELECT * FROM activities WHERE id = ?", (int(cur.lastrowid),)).fetchone())
    finally:
        conn.close()
    return JSONResponse({"activity": mask_activity(activity, session["role"])}, status_code=201)


@app.patch("/api/activities/{activity_id}")
async def activity_update(activity_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "activities", "update")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE activities SET
              is_done = COALESCE(?, is_done), title = COALESCE(?, title),
              description = COALESCE(?, description), priority = COALESCE(?, priority),
              due_at = COALESCE(?, due_at)
            WHERE id = ?
            """,
            (
                int(body["is_done"]) if body.get("is_done") is not None else None,
                body.get("title"),
                body.get("description"),
                body.get("priority"),
                body.get("due_at"),
                activity_id,
            ),
        )
        conn.commit()
        activity = row_to_dict(conn.execute("SELECT * FROM activities WHERE id = ?", (activity_id,)).fetchone())
    finally:
        conn.close()
    return {"activity": mask_activity(activity, session["role"])}


@app.delete("/api/activities/{activity_id}")
def activity_delete(activity_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "activities", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM activities WHERE id = ?", (activity_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@app.get("/api/products")
def products_get(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "products", "read")
    if err:
        return err
    return {"products": list_products(session["role"])}


@app.post("/api/products")
async def products_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = _authorize(request, authorization, "products", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("name") or not body.get("sku"):
        return JSONResponse({"error": "SKU and product name are required"}, status_code=400)
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO products (sku, name, category, unit_price, description, in_stock) VALUES (?, ?, ?, ?, ?, ?)",
            (
                str(body["sku"]).upper(),
                str(body["name"]),
                str(body.get("category") or "Electronics"),
                float(body.get("unit_price") or 0),
                str(body.get("description") or ""),
                int(body.get("in_stock") if body.get("in_stock") is not None else 100),
            ),
        )
        conn.commit()
        product = row_to_dict(conn.execute("SELECT * FROM products WHERE id = ?", (int(cur.lastrowid),)).fetchone())
    finally:
        conn.close()
    return JSONResponse({"product": mask_product(product, session["role"])}, status_code=201)


@app.get("/api/quotes")
def quotes_get(
    request: Request,
    dealId: int | None = None,
    authorization: str | None = Header(default=None),
):
    _, err = _authorize(request, authorization, "quotes", "read")
    if err:
        return err
    return {"quotes": list_quotes(dealId)}


@app.post("/api/quotes")
async def quotes_create(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "quotes", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("subject"):
        return JSONResponse({"error": "Quote subject is required"}, status_code=400)

    raw_items = body.get("items") if isinstance(body.get("items"), list) else []
    computed_items = []
    for item in raw_items:
        qty = float(item.get("quantity") or 1)
        price = float(item.get("unit_price") or 0)
        disc = float(item.get("discount_pct") or 0)
        total = qty * price * (1.0 - disc / 100.0)
        computed_items.append(
            {
                "product_id": int(item["product_id"]) if item.get("product_id") else None,
                "name": str(item.get("name") or "Line Item"),
                "quantity": qty,
                "unit_price": price,
                "discount_pct": disc,
                "total": total,
            }
        )

    subtotal = sum(it["total"] for it in computed_items)
    disc_amt = float(body.get("discount_amount") or 0)
    tax_amt = float(body.get("tax_amount") or 0)
    grand_total = max(0.0, subtotal - disc_amt + tax_amt)

    conn = get_connection()
    try:
        cnt = int(conn.execute("SELECT COUNT(*) AS c FROM quotes").fetchone()["c"])
        quote_number = f"QT-2026-{cnt + 1:03d}"
        valid_until = str(
            body.get("valid_until") or (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
        )
        q_cur = conn.execute(
            """
            INSERT INTO quotes (
              quote_number, subject, deal_id, contact_id, account_id, status,
              valid_until, subtotal, discount_amount, tax_amount, grand_total, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                quote_number,
                str(body["subject"]),
                int(body["deal_id"]) if body.get("deal_id") else None,
                int(body["contact_id"]) if body.get("contact_id") else None,
                int(body["account_id"]) if body.get("account_id") else None,
                str(body.get("status") or "Draft"),
                valid_until,
                subtotal,
                disc_amt,
                tax_amt,
                grand_total,
                str(body.get("notes") or ""),
            ),
        )
        quote_id = int(q_cur.lastrowid)
        for it in computed_items:
            conn.execute(
                "INSERT INTO quote_items (quote_id, product_id, name, quantity, unit_price, discount_pct, total) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (quote_id, it["product_id"], it["name"], it["quantity"], it["unit_price"], it["discount_pct"], it["total"]),
            )
        conn.commit()
    finally:
        conn.close()

    created = next((q for q in list_quotes() if q["id"] == quote_id), None)
    return JSONResponse({"quote": created}, status_code=201)


@app.patch("/api/quotes/{quote_id}")
async def quote_update(quote_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "quotes", "update")
    if err:
        return err
    body = await request.json()
    conn = get_connection()
    try:
        conn.execute("UPDATE quotes SET status = COALESCE(?, status) WHERE id = ?", (body.get("status"), quote_id))
        conn.commit()
        quote = row_to_dict(conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone())
    finally:
        conn.close()
    return {"quote": quote}


@app.delete("/api/quotes/{quote_id}")
def quote_delete(quote_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "quotes", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@app.get("/api/attributes")
def attributes_get(
    request: Request,
    entityType: str | None = None,
    authorization: str | None = Header(default=None),
):
    _, err = _authorize(request, authorization, "attributes", "read")
    if err:
        return err
    return {"attributes": list_custom_attributes(entityType)}


@app.post("/api/attributes")
async def attributes_create(request: Request, authorization: str | None = Header(default=None)):
    _, err = _authorize(request, authorization, "attributes", "create")
    if err:
        return err
    body = await request.json()
    if not body.get("label"):
        return JSONResponse({"error": "Label is required"}, status_code=400)
    entity_type = str(body.get("entity_type") or "deal")
    raw_code = body.get("code") or "".join(ch if ch.isalnum() else "_" for ch in str(body["label"]).lower()).strip("_")
    opts = body.get("options")
    opts_list = (
        opts
        if isinstance(opts, list)
        else [s.strip() for s in str(opts or "").split(",") if s.strip()]
    )
    conn = get_connection()
    try:
        m = int(
            conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS m FROM custom_attributes WHERE entity_type = ?",
                (entity_type,),
            ).fetchone()["m"]
        )
        conn.execute(
            "INSERT INTO custom_attributes (entity_type, code, label, field_type, options_json, is_required, sort_order) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                entity_type,
                raw_code,
                str(body["label"]),
                str(body.get("field_type") or "text"),
                json.dumps(opts_list),
                1 if body.get("is_required") else 0,
                m + 1,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return JSONResponse({"attributes": list_custom_attributes()}, status_code=201)


@app.delete("/api/attributes")
def attributes_delete(
    request: Request,
    id: int | None = None,
    authorization: str | None = Header(default=None),
):
    _, err = _authorize(request, authorization, "attributes", "delete")
    if err:
        return err
    if id is None:
        return JSONResponse({"error": "id required"}, status_code=400)
    conn = get_connection()
    try:
        conn.execute("DELETE FROM custom_attributes WHERE id = ?", (id,))
        conn.commit()
    finally:
        conn.close()
    return {"attributes": list_custom_attributes()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=os.getenv("PYTHON_BACKEND_HOST", "127.0.0.1"),
        port=int(os.getenv("PYTHON_BACKEND_PORT", "8000")),
        reload=False,
    )
