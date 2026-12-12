"""CRM custom attributes CRUD routes."""
from __future__ import annotations

import json

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_custom_attributes
from ..db.client import get_connection
from ..policy.pep import authorize_request

router = APIRouter(tags=["attributes"])


@router.get("/api/attributes")
def attributes_get(
    request: Request,
    entityType: str | None = None,
    authorization: str | None = Header(default=None),
):
    _, err = authorize_request(request, authorization, "attributes", "read")
    if err:
        return err
    return {"attributes": list_custom_attributes(entityType)}


@router.post("/api/attributes")
async def attributes_create(request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "attributes", "create")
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


@router.delete("/api/attributes")
def attributes_delete(
    request: Request,
    id: int | None = None,
    authorization: str | None = Header(default=None),
):
    _, err = authorize_request(request, authorization, "attributes", "delete")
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
