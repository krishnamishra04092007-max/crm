"""Single-place mapping between PostgreSQL philco schema and frontend contract shapes."""
from __future__ import annotations

from typing import Any

DB_TASK_STATUSES: tuple[str, ...] = (
    "assigned",
    "in_progress",
    "in_review",
    "approved",
    "filed",
)

TASK_STATUS_LABEL: dict[str, str] = {
    "assigned": "Assigned",
    "in_progress": "In Progress",
    "in_review": "In Review",
    "approved": "Approved",
    "filed": "Completed",
}

ROLE_META: dict[str, tuple[str, str]] = {
    "manager": ("Managing Partner · Full Access", "Management"),
    "hr": ("HR Operations · Partial Access", "HR Operations"),
    "intern": ("Task Team 1 · Task Access Only", "Task Team 1"),
}

ALLOWED_TASK_COLUMNS_BASE: tuple[str, ...] = (
    "id",
    "team",
    "matter_id",
    "title",
    "practice",
    "status",
    "owner",
    "assignee",
    "reviewer",
    "office",
    "due",
    "hours_logged",
    "summary",
    "steps",
    "resources",
)

MANAGER_TASK_COLUMNS: tuple[str, ...] = ALLOWED_TASK_COLUMNS_BASE + ("hourly_rate_usd",)


def normalize_task_status(raw_status: str) -> str | None:
    if not isinstance(raw_status, str):
        return None
    val = raw_status.strip().lower()
    if val in DB_TASK_STATUSES:
        return val
    return None


def map_user_row(row: dict[str, Any]) -> dict[str, Any]:
    role = str(row["role"])
    title, team = ROLE_META.get(role, ("Staff", "General"))
    return {
        "email": row["email"],
        "role": role,
        "displayName": row["display_name"],
        "title": title,
        "team": team,
    }


def map_task_row(row: dict[str, Any], *, include_rate: bool) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": row["id"],
        "team": row["team"],
        "matterId": row.get("matter_id"),
        "title": row["title"],
        "practice": row["practice"],
        "status": row["status"],
        "owner": row["owner"],
        "assignee": row.get("assignee"),
        "reviewer": row["reviewer"],
        "office": row["office"],
        "due": str(row["due"]),
        "hoursLogged": float(row["hours_logged"]),
        "summary": row["summary"],
        "steps": list(row.get("steps") or []),
        "resources": list(row.get("resources") or []),
    }
    if include_rate and "hourly_rate_usd" in row and row["hourly_rate_usd"] is not None:
        item["hourlyRateUsd"] = float(row["hourly_rate_usd"])
    return item
