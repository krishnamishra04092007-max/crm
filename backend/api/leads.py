"""CRM leads CRUD and conversion routes."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import get_deal_by_id, list_leads, mask_lead
from ..db.client import get_connection, row_to_dict
from ..policy.pep import authorize_request

router = APIRouter(tags=["leads"])


@router.get("/api/leads")
def leads_get(
    request: Request,
    status: str | None = None,
    search: str | None = None,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "leads", "read")
    if err or not session:
        return err
    return {"leads": list_leads(status=status, search=search, role=session["role"])}


@router.post("/api/leads")
async def leads_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "leads", "create")
    if err or not session:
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


@router.patch("/api/leads/{lead_id}")
async def lead_update(lead_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "leads", "update")
    if err or not session:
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


@router.delete("/api/leads/{lead_id}")
def lead_delete(lead_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "leads", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}


@router.post("/api/leads/{lead_id}/convert")
async def lead_convert(lead_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "leads", "convert")
    if err or not session:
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
