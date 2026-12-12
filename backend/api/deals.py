"""CRM deals CRUD routes."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import (
    get_deal_by_id,
    list_activities,
    list_deals,
    list_quotes,
)
from ..db.client import get_connection
from ..policy.pep import authorize_request

router = APIRouter(tags=["deals"])


@router.get("/api/deals")
def deals_list(
    request: Request,
    pipelineId: int | None = None,
    stageId: int | None = None,
    search: str | None = None,
    owner: str | None = None,
    authorization: str | None = Header(default=None),
):
    session, err = authorize_request(request, authorization, "deals", "read")
    if err or not session:
        return err
    return {
        "deals": list_deals(
            pipeline_id=pipelineId, stage_id=stageId, search=search, owner=owner, role=session["role"]
        )
    }


@router.post("/api/deals")
async def deals_create(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "deals", "create")
    if err or not session:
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


@router.get("/api/deals/{deal_id}")
def deal_detail(deal_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "deals", "read")
    if err or not session:
        return err
    role = session["role"]
    deal = get_deal_by_id(deal_id, role)
    if not deal:
        return JSONResponse({"error": "Deal not found"}, status_code=404)
    quotes = [] if role == "intern" else list_quotes(deal_id)
    return {"deal": deal, "activities": list_activities(deal_id=deal_id, role=role), "quotes": quotes}


@router.patch("/api/deals/{deal_id}")
async def deal_update(deal_id: int, request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "deals", "update")
    if err or not session:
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


@router.delete("/api/deals/{deal_id}")
def deal_delete(deal_id: int, request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "deals", "delete")
    if err:
        return err
    conn = get_connection()
    try:
        conn.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
        conn.commit()
    finally:
        conn.close()
    return {"deleted": True}
