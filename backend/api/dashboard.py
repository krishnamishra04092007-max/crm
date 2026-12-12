"""Dashboard and global search routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request

from ..crm.repositories import (
    get_dashboard_summary,
    list_accounts,
    list_contacts,
    list_deals,
    list_leads,
)
from ..policy.pep import authorize_request

router = APIRouter(tags=["dashboard"])


@router.get("/api/dashboard")
def dashboard(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "dashboard", "read")
    if err or not session:
        return err
    return get_dashboard_summary(session["role"])


@router.get("/api/search")
def global_search(
    request: Request,
    q: str = Query(default=""),
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "search", "read")
    if err or not session:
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
