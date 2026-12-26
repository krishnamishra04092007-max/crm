"""Single capability table mapping Philco copilot intents to permitted roles."""
from __future__ import annotations

from typing import Any

INTENT_ROLES: dict[str, frozenset[str]] = {
    "greeting": frozenset({"manager", "hr", "intern"}),
    "task_detail": frozenset({"manager", "hr", "intern"}),
    "task_list": frozenset({"manager", "hr", "intern"}),
    "billing_summary": frozenset({"manager"}),
    "billing_overdue": frozenset({"manager"}),
    "billing_forecast": frozenset({"manager"}),
    "matters_wip": frozenset({"manager"}),
    "client_directory": frozenset({"manager", "hr"}),
    "client_financials": frozenset({"manager"}),
    "billing_rates": frozenset({"manager"}),
    "practice_areas": frozenset({"manager"}),
    "handbook_faq": frozenset({"manager", "hr", "intern"}),
    "passage_search": frozenset({"manager", "hr", "intern"}),
}

ROLE_LABELS: dict[str, str] = {
    "manager": "Manager",
    "hr": "HR",
    "intern": "Intern",
}


def has_capability(role: str, intent: str) -> bool:
    allowed = INTENT_ROLES.get(intent)
    if not allowed:
        return False
    return role in allowed


def restricted_response(role: str, *, as_of: str = "2025-12-31") -> dict[str, Any]:
    label = ROLE_LABELS.get(role, "User")
    return {
        "title": "Access Restricted",
        "badge": f"{label} · Restricted",
        "restricted": True,
        "body": "Your current role does not have permission to access that information.",
        "spoken": "Your current role does not have permission to access that information.",
        "bullets": [],
        "resources": [],
        "meta": f"as of {as_of}",
    }
