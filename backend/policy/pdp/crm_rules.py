"""CRM, catalog, and governance endpoint PDP rules (deny by default)."""
from __future__ import annotations

from typing import Any

from .rag_rules import (
    RAG_DOC_TYPES_BY_ROLE,
    SCHEMA_RELATIONS_BY_ROLE,
    _sync_rag_rules_from_config,
)
from .roles import ROLE_PROFILES, PolicyDecision, _sync_roles_from_config, validate_role
from .sql_rules import SQL_ACCESS_RULES, _sync_sql_rules_from_config

CRM_PERMISSIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "rbac_matrix": {"read": ("intern", "hr", "manager")},
    "audit_logs": {"read": ("manager",)},
    "dashboard": {"read": ("intern", "hr", "manager")},
    "search": {"read": ("intern", "hr", "manager")},
    "clients": {
        "read": ("hr", "manager"),
    },
    "matters": {
        "read": ("manager",),
    },
    "tasks": {
        "read": ("intern", "hr", "manager"),
    },
    "messages": {
        "read": ("intern", "hr", "manager"),
    },
    "handbook": {
        "read": ("intern", "hr", "manager"),
    },
    "faqs": {
        "read": ("intern", "hr", "manager"),
    },
    "invoices": {
        "read": ("manager",),
    },
    "practice_areas": {
        "read": ("manager",),
    },
    "billing_rates": {
        "read": ("manager",),
    },
    "deals": {
        "read": ("intern", "hr", "manager"),
        "create": ("hr", "manager"),
        "update": ("hr", "manager"),
        "delete": ("manager",),
    },
    "pipelines": {
        "read": ("intern", "hr", "manager"),
        "create": ("manager",),
        "update": ("manager",),
    },
    "leads": {
        "read": ("intern", "hr", "manager"),
        "create": ("hr", "manager"),
        "update": ("hr", "manager"),
        "convert": ("hr", "manager"),
        "delete": ("manager",),
    },
    "contacts": {
        "read": ("intern", "hr", "manager"),
        "create": ("manager",),
        "update": ("manager",),
        "delete": ("manager",),
    },
    "accounts": {
        "read": ("intern", "hr", "manager"),
        "create": ("hr", "manager"),
        "delete": ("manager",),
    },
    "activities": {
        "read": ("intern", "hr", "manager"),
        "create": ("hr", "manager"),
        "update": ("hr", "manager"),
        "delete": ("manager",),
    },
    "products": {
        "read": ("intern", "hr", "manager"),
        "create": ("manager",),
    },
    "quotes": {
        "read": ("hr", "manager"),
        "create": ("hr", "manager"),
        "update": ("hr", "manager"),
        "delete": ("manager",),
    },
    "attributes": {
        "read": ("intern", "hr", "manager"),
        "create": ("manager",),
        "delete": ("manager",),
    },
    "rag_reindex": {
        "execute": ("manager",),
    },
}


def evaluate_crm_access(role_input: str, resource: str, action: str) -> PolicyDecision:
    role = validate_role(role_input)
    allowed_roles = CRM_PERMISSIONS.get(resource, {}).get(action, ())
    if role not in allowed_roles:
        return PolicyDecision(
            allowed=False,
            role=role,
            action=f"{resource}_{action}",
            resource=resource,
            reason=f"Role '{role}' is denied '{action}' access on '{resource}'.",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )
    return PolicyDecision(
        allowed=True,
        role=role,
        action=f"{resource}_{action}",
        resource=resource,
        reason=f"Role '{role}' permitted '{action}' on '{resource}'.",
        allowed_doc_types=list(RAG_DOC_TYPES_BY_ROLE[role]),
        allowed_schema_relations=list(SCHEMA_RELATIONS_BY_ROLE[role]),
        projected_columns=[],
    )


def get_role_matrix() -> dict[str, Any]:
    _sync_roles_from_config()
    _sync_rag_rules_from_config()
    _sync_sql_rules_from_config()
    sql_templates = []
    for qid, rule in SQL_ACCESS_RULES.items():
        access_by_role = {}
        for role in ROLE_PROFILES:
            cols = rule["columns_by_role"].get(role) or []
            access_by_role[role] = {
                "allowed": bool(cols),
                "columns": list(cols),
            }
        sql_templates.append(
            {
                "query_id": qid,
                "title": rule["title"],
                "description": rule["description"],
                "resource": rule["resource"],
                "access_by_role": access_by_role,
            }
        )

    sanitized_roles = {
        k: {key: val for key, val in prof.items() if key not in ("demo_pin", "pin")}
        for k, prof in ROLE_PROFILES.items()
    }

    return {
        "roles": sanitized_roles,
        "rag_doc_types_by_role": {k: list(v) for k, v in RAG_DOC_TYPES_BY_ROLE.items()},
        "schema_relations_by_role": {k: list(v) for k, v in SCHEMA_RELATIONS_BY_ROLE.items()},
        "sql_templates": sql_templates,
    }
