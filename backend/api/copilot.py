"""Copilot RAG, vector search, reindex, and projected SQL routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..policy.pep import (
    authorize_request,
    enforce_rag_search,
    enforce_sql_query,
    require_session,
)
from ..query.pipeline import enforce_rag_ask, enforce_rag_ask_stream

router = APIRouter(tags=["copilot"])


@router.post("/api/copilot/ask")
async def copilot_ask(request: Request, authorization: str | None = Header(default=None)):
    session, err = require_session(request, authorization)
    if err or not session:
        return err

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
        top_k=int(body.get("top_k") or 3),
        operator_id=session["operator_id"],
        history=history,
    )


@router.post("/api/copilot/ask-stream")
async def copilot_ask_stream(request: Request, authorization: str | None = Header(default=None)):
    session, err = require_session(request, authorization)
    if err or not session:
        return err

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

    stream = enforce_rag_ask_stream(
        role=session["role"],
        question=question,
        doc_type=str(body["doc_type"]) if body.get("doc_type") else None,
        top_k=int(body.get("top_k") or 3),
        operator_id=session["operator_id"],
        history=history,
    )
    return StreamingResponse(stream, media_type="application/x-ndjson")


@router.post("/api/rag/search")
async def rag_search(request: Request, authorization: str | None = Header(default=None)):
    session, err = require_session(request, authorization)
    if err or not session:
        return err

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


@router.post("/api/rag/reindex")
async def rag_reindex(request: Request, authorization: str | None = Header(default=None)):
    session, err = authorize_request(request, authorization, "rag_reindex", "execute")
    if err or not session:
        return err
    from ..ingestion.pipeline import run_ingestion

    body = await request.json() if request.headers.get("content-length") else {}
    return run_ingestion(
        role=session["role"],
        dry_run=bool(body.get("dry_run", False)),
        force_embed=bool(body.get("force", False)),
        operator_id=session.get("operator_id"),
    )


@router.post("/api/copilot/sql")
async def copilot_sql(request: Request, authorization: str | None = Header(default=None)):
    session, err = require_session(request, authorization)
    if err or not session:
        return err

    body = await request.json()
    query_id = str(body.get("query_id") or "").strip()
    if not query_id:
        return JSONResponse({"error": "query_id is required"}, status_code=400)

    limit = int(body["limit"]) if body.get("limit") else None
    return enforce_sql_query(session["role"], query_id, limit=limit, operator_id=session["operator_id"])
