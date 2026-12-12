"""CRM accounts CRUD routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_accounts, mask_account
from ..db.client import get_connection, row_to_dict
from ..policy.pep import authorize_request

router = APIRouter(tags=["accounts"])


@router.get("/api/accounts")
def accounts_get(request: Request, search: str | None = None, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "accounts", "read")
    if err or not session:
        return err
    return {"accounts": list_accounts(search=search, role=session["role"])}


@router.post("/api/accounts")
async def accounts_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "accounts", "create")
    if err or not session:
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


@router.delete("/api/accounts/{account_id}")
def account_delete(account_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "accounts", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}
