"""Ingestion PEP boundary (gating DB extraction and tagging access metadata)."""
from __future__ import annotations

from typing import Any

from ...audit.logger import log_audit_event
from ..pdp import RAG_DOC_TYPES_BY_ROLE, ROLES, evaluate_crm_access


def authorize_ingestion(role: str, operator_id: str | None = None) -> bool:
    decision = evaluate_crm_access(role, "rag_reindex", "execute")
    log_audit_event(
        role=decision.role,
        action="rag_ingest",
        resource=decision.resource,
        decision="ALLOW" if decision.allowed else "DENY",
        reason=decision.reason,
        request_detail=f"operator={operator_id or ''}",
        result_count=0,
    )
    return decision.allowed


def tag_document_access(doc_type: str, source_table: str) -> dict[str, Any]:
    allowed_roles = [r for r in ROLES if doc_type in RAG_DOC_TYPES_BY_ROLE[r]]
    return {
        "doc_type": doc_type,
        "source_table": source_table,
        "allowed_roles": allowed_roles,
    }
