"""SQL template access and column-projection PDP rules loaded from active domain config."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ...domain import get_domain_config, resolve_domain_config_path
from .rag_rules import RAG_DOC_TYPES_BY_ROLE, SCHEMA_RELATIONS_BY_ROLE, _sync_rag_rules_from_config
from .roles import PolicyDecision, validate_role

SQL_ACCESS_RULES: dict[str, dict[str, Any]] = {}
_SYNCED_DOMAIN_PATH: Path | None = None


def _sync_sql_rules_from_config(*, force: bool = False) -> None:
    global _SYNCED_DOMAIN_PATH
    current_path = resolve_domain_config_path()
    if not force and _SYNCED_DOMAIN_PATH == current_path and SQL_ACCESS_RULES:
        return
    cfg = get_domain_config()
    SQL_ACCESS_RULES.clear()
    for qid, tmpl in cfg.sql_templates.items():
        SQL_ACCESS_RULES[qid] = {
            "query_id": tmpl.query_id,
            "title": tmpl.title,
            "description": tmpl.description,
            "resource": tmpl.resource,
            "columns_by_role": {r: list(cols) for r, cols in tmpl.columns_by_role.items()},
        }
    _SYNCED_DOMAIN_PATH = current_path


_sync_sql_rules_from_config(force=True)


def evaluate_sql_access(role_input: str, query_id: str) -> PolicyDecision:
    _sync_rag_rules_from_config()
    _sync_sql_rules_from_config()
    role = validate_role(role_input)
    rule = SQL_ACCESS_RULES.get(query_id)
    if not rule:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="sql_query",
            resource=query_id,
            reason=f"Unknown SQL template '{query_id}'.",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )
    cols = rule["columns_by_role"].get(role)
    if not cols:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="sql_query",
            resource=rule["resource"],
            reason=f"Role '{role}' is denied access to '{rule['resource']}' ({query_id}).",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )
    return PolicyDecision(
        allowed=True,
        role=role,
        action="sql_query",
        resource=rule["resource"],
        reason=f"Role '{role}' permitted on '{rule['resource']}' with {len(cols)} projected columns.",
        allowed_doc_types=list(RAG_DOC_TYPES_BY_ROLE[role]),
        allowed_schema_relations=list(SCHEMA_RELATIONS_BY_ROLE[role]),
        projected_columns=list(cols),
    )
