"""CRM contacts CRUD routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_contacts, mask_contact
from ..db.client import get_connection, row_to_dict
from ..policy.pep import authorize_request

router = APIRouter(tags=["contacts"])


@router.get("/api/contacts")
def contacts_get(request: Request, search: str | None = None, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "contacts", "read")
    if err or not session:
        return err
    return {"contacts": list_contacts(search=search, role=session["role"])}


@router.post("/api/contacts")
async def contacts_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "contacts", "create")
    if err or not session:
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


@router.patch("/api/contacts/{contact_id}")
async def contact_update(contact_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "contacts", "update")
    if err or not session:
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


@router.delete("/api/contacts/{contact_id}")
def contact_delete(contact_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "contacts", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}
