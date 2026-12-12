"""Ingestion PEP boundary (gating DB extraction and tagging access metadata)."""
from __future__ import annotations

from typing import Any

from ...audit.logger import log_audit_event
from ..pdp import (
    DOC_TYPE_SENSITIVITY,
    RAG_DOC_TYPES_BY_ROLE,
    ROLES,
    evaluate_crm_access,
    evaluate_ingestion_document,
)


def authorize_ingestion(role: str, operator_id: str | None = None, *, audit: bool = True) -> bool:
    decision = evaluate_crm_access(role, "rag_reindex", "execute")
    if audit:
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
        "sensitivity": DOC_TYPE_SENSITIVITY.get(doc_type, "restricted"),
        "restricted_from_intern": "intern" not in allowed_roles,
    }


def enforce_ingestion_documents(
    role: str,
    documents: list[dict[str, Any]],
    *,
    operator_id: str | None = None,
    audit: bool = True,
) -> list[dict[str, Any]]:
    """Verify caller and every document's (doc_type, source_table) against PDP, attaching access metadata."""
    if not authorize_ingestion(role, operator_id=operator_id, audit=audit):
        raise PermissionError(f"Role '{role}' is not authorized to execute RAG ingestion.")

    tagged: list[dict[str, Any]] = []
    for doc in documents:
        doc_key = str(doc.get("doc_key") or "").strip()
        doc_type = str(doc.get("doc_type") or "").strip()
        source_table = str(doc.get("source_table") or "").strip()
        content = str(doc.get("content") or "").strip()
        if not doc_key or not doc_type or not source_table or not content:
            raise ValueError(f"Incomplete ingestion document record: {doc_key or '<missing>'}")

        decision = evaluate_ingestion_document(role, doc_type, source_table)
        if not decision.allowed:
            if audit:
                log_audit_event(
                    role=decision.role,
                    action="rag_ingest_doc",
                    resource=decision.resource,
                    decision="DENY",
                    reason=decision.reason,
                    request_detail=f"doc_key={doc_key}; operator={operator_id or ''}",
                    result_count=0,
                )
            raise PermissionError(decision.reason)

        meta = dict(doc.get("metadata") or {})
        meta["access"] = tag_document_access(doc_type, source_table)
        tagged.append(
            {
                "doc_key": doc_key,
                "doc_type": doc_type,
                "source_table": source_table,
                "content": content,
                "metadata": meta,
            }
        )

    return tagged
