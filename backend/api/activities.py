"""CRM activities CRUD routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_activities, mask_activity
from ..db.client import get_connection, row_to_dict
from ..policy.pep import authorize_request

router = APIRouter(tags=["activities"])


@router.get("/api/activities")
def activities_get(
    request: Request,
    dealId: int | None = None,
    leadId: int | None = None,
    type: str | None = None,
    onlyOpen: bool = False,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "activities", "read")
    if err or not session:
        return err
    return {
        "activities": list_activities(
            deal_id=dealId, lead_id=leadId, act_type=type, only_open=onlyOpen, role=session["role"]
        )
    }


@router.post("/api/activities")
async def activities_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "activities", "create")
    if err or not session:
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


@router.patch("/api/activities/{activity_id}")
async def activity_update(activity_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "activities", "update")
    if err or not session:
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


@router.delete("/api/activities/{activity_id}")
def activity_delete(activity_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "activities", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM activities WHERE id = ?", (activity_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}
