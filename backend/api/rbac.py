"""RBAC policy matrix and audit log routes."""
from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request

from ..audit.logger import list_recent_audit_logs
from ..policy.pdp import get_role_matrix
from ..policy.pep import authorize_request

router = APIRouter(tags=["rbac"])


@router.get("/api/rbac/matrix")
def rbac_matrix(request: Request, authorization: str | None = Header(default=None)):
    _, err = authorize_request(request, authorization, "rbac_matrix", "read")
    if err:
        return err
    return get_role_matrix()


@router.get("/api/rbac/audit-logs")
def rbac_audit_logs(
    request: Request,
    limit: int = Query(default=60, ge=1, le=200),
    authorization: str | None = Header(default=None),
):
    _, err = authorize_request(request, authorization, "audit_logs", "read")
    if err:
        return err
    return {"allowed": True, "logs": list_recent_audit_logs(limit)}
