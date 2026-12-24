"""Ingestion PEP boundary (gating DB extraction and tagging access metadata)."""
from __future__ import annotations

from typing import Any

from ...audit.logger import log_audit_event
from ...domain import get_domain_config
from ..pdp import (
    DOC_TYPE_SENSITIVITY,
    RAG_DOC_TYPES_BY_ROLE,
    ROLES,
    evaluate_crm_access,
    evaluate_ingestion_document,
)


def authorize_ingestion(role: str, operator_id: str | None = None, *, audit: bool = True) -> bool:
    cfg = get_domain_config()
    if cfg.name == "ecommerce_crm":
        decision = evaluate_crm_access(role, "rag_reindex", "execute")
        allowed = decision.allowed
        res_role, res_name, res_reason = decision.role, decision.resource, decision.reason
    else:
        norm = (role or "").strip().lower()
        allowed = norm == cfg.roles[-1]
        res_role = norm if norm in cfg.roles else cfg.roles[0]
        res_name = "rag_reindex"
        res_reason = (
            f"Role '{res_role}' permitted 'execute' on 'rag_reindex'."
            if allowed
            else f"Role '{role}' is denied 'execute' access on 'rag_reindex'."
        )
    if audit:
        log_audit_event(
            role=res_role,
            action="rag_ingest",
            resource=res_name,
            decision="ALLOW" if allowed else "DENY",
            reason=res_reason,
            request_detail=f"operator={operator_id or ''}",
            result_count=0,
        )
    return allowed


def authorize_pdf_upload(
    role: str,
    filename: str,
    byte_size: int,
    *,
    operator_id: str | None = None,
    audit: bool = True,
) -> str:
    """Ingestion PEP for user-uploaded PDFs: any valid domain role may upload; reject unknown roles."""
    cfg = get_domain_config()
    norm = (role or "").strip().lower()
    allowed = norm in cfg.roles
    audit_role = norm if allowed else (cfg.roles[0] if cfg.roles else "intern")
    reason = (
        f"Role '{norm}' permitted to upload PDF '{filename}' ({byte_size} bytes)."
        if allowed
        else f"Unknown or unauthorized role '{role}' denied PDF upload."
    )
    if audit:
        log_audit_event(
            role=audit_role,
            action="pdf_upload",
            resource="uploaded_documents",
            decision="ALLOW" if allowed else "DENY",
            reason=reason,
            request_detail=f"filename={filename}; size={byte_size}; operator={operator_id or ''}",
            result_count=0,
        )
    if not allowed:
        raise PermissionError(reason)
    return norm


def tag_document_access(doc_type: str, source_table: str) -> dict[str, Any]:
    cfg = get_domain_config()
    dt_cfg = cfg.doc_types.get(doc_type)
    if dt_cfg:
        allowed_roles = list(dt_cfg.allowed_roles)
        sensitivity = dt_cfg.sensitivity
    else:
        allowed_roles = [r for r in ROLES if doc_type in RAG_DOC_TYPES_BY_ROLE.get(r, ())]
        sensitivity = DOC_TYPE_SENSITIVITY.get(doc_type, "restricted")
    lowest_role = cfg.roles[0] if cfg.roles else "intern"
    return {
        "doc_type": doc_type,
        "source_table": source_table,
        "allowed_roles": allowed_roles,
        "sensitivity": sensitivity,
        "restricted_from_intern": lowest_role not in allowed_roles,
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

        decision = evaluate_ingestion_document(
            role,
            doc_type,
            source_table,
            ingestion_source_id=doc.get("source_id"),
        )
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
