"""CRM pipelines and pipeline stages routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from ..crm.repositories import list_pipelines
from ..db.client import get_connection
from ..policy.pep import authorize_request

router = APIRouter(tags=["pipelines"])


@router.get("/api/pipelines")
def pipelines_get(request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "pipelines", "read")
    if err:
        return err
    return {"pipelines": list_pipelines()}


@router.post("/api/pipelines")
async def pipelines_post(request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "pipelines", "create")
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


@router.patch("/api/pipelines")
async def pipelines_patch(request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "pipelines", "update")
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
