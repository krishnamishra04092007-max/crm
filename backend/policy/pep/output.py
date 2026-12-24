"""Output PEP boundary: enforces PDP rules on all RAG, SQL, and LLM responses (fail-closed)."""
from __future__ import annotations

from typing import Any

from ...audit.logger import log_audit_event
from ...domain import get_domain_config
from ..pdp import evaluate_rag_output
from ..pdp.rag_rules import is_hit_visible_to_caller


def _safe_audit_deny(*, role: str, action: str, resource: str, reason: str, detail: str) -> int | None:
    try:
        return log_audit_event(
            role=role,
            action=action,
            resource=resource,
            decision="DENY",
            reason=reason,
            request_detail=detail,
            result_count=0,
        )
    except Exception:
        return None


def _build_blocked_payload(
    payload: dict[str, Any] | Any,
    *,
    role: str,
    resource: str,
    reason: str,
    audit_id: int | None,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "allowed": False,
        "decision": "DENY",
        "audit_id": audit_id,
        "role": role,
        "resource": resource,
        "reason": reason,
    }
    src = payload if isinstance(payload, dict) else {}

    is_sql = "query_id" in src
    is_ask = "answer" in src or "steps" in src or "table" in src

    if is_sql:
        base["query_id"] = src["query_id"]
        base["columns"] = []
        base["rows"] = []
        base["sql"] = None

    if is_ask or (not is_sql and "hits" not in src):
        base["answer"] = f"ACCESS DENIED [{role.upper()}]: {reason}"
        base["steps"] = [{"label": f"RBAC Output PEP ({role})", "status": "denied", "detail": reason}]
        base["table"] = None
        base["hits"] = []
        base["allowed_doc_types"] = []
        if "models" in src:
            base["models"] = src["models"]
    elif "hits" in src:
        base["hits"] = []
        if "allowed_doc_types" in src:
            base["allowed_doc_types"] = []
        if "embed_model" in src:
            base["embed_model"] = src["embed_model"]

    return base


def enforce_output_policy(
    role: str,
    payload: dict[str, Any],
    *,
    operator_id: str | None = None,
    action: str = "output_pep",
) -> dict[str, Any]:
    """Validate LLM answers, SQL tables, and RAG hits against PDP rules; block on violation or error."""
    role_label = str(role or "unknown").strip().lower() or "unknown"
    prefix = f"[{operator_id}] " if operator_id else ""

    try:
        if not isinstance(payload, dict):
            raise ValueError("Output payload must be a dictionary.")

        answer = payload.get("answer") or ""
        hits = payload.get("hits") if "hits" in payload else None
        if "table" in payload:
            table = payload.get("table")
        elif payload.get("query_id") is not None and (payload.get("allowed") is True or payload.get("rows")):
            table = {
                "query_id": payload.get("query_id"),
                "columns": payload.get("columns"),
                "rows": payload.get("rows"),
            }
        else:
            table = None

        decision = evaluate_rag_output(
            role,
            answer=answer,
            table=table,
            hits=hits,
            operator_id=operator_id,
        )
        if not decision.allowed:
            reason = f"Output PEP blocked response: {decision.reason}"
            audit_reason = reason
            if isinstance(hits, list):
                denied_keys = [
                    str(h.get("doc_key") or "unknown")
                    for h in hits
                    if isinstance(h, dict) and not is_hit_visible_to_caller(role, h, operator_id=operator_id)
                ]
                if denied_keys:
                    audit_reason = f"{reason} [doc_key={','.join(denied_keys[:3])}]"
            audit_id = _safe_audit_deny(
                role=decision.role,
                action=action,
                resource=decision.resource,
                reason=audit_reason,
                detail=f"{prefix}output_pep_block",
            )
            return _build_blocked_payload(
                payload,
                role=decision.role,
                resource=decision.resource,
                reason=reason,
                audit_id=audit_id,
            )

        return payload
    except Exception as exc:
        reason = f"Output PEP check failed closed ({type(exc).__name__})."
        try:
            valid_roles = get_domain_config().roles
        except Exception:
            valid_roles = ("intern", "analyst", "manager")
        audit_role = role_label if role_label in valid_roles else valid_roles[0]
        audit_id = _safe_audit_deny(
            role=audit_role,
            action=action,
            resource="output_pep:error",
            reason=reason,
            detail=f"{prefix}output_pep_exception={exc}",
        )
        return _build_blocked_payload(
            payload,
            role=audit_role,
            resource="output_pep:error",
            reason=reason,
            audit_id=audit_id,
        )
