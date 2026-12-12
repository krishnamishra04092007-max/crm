"""Role definitions, environment secret/PIN configuration, and PolicyDecision model."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
load_dotenv(ROOT_DIR / ".env", override=False)

ROLES: tuple[str, ...] = ("intern", "analyst", "manager")

ROLE_PROFILES: dict[str, dict[str, Any]] = {
    "intern": {
        "role": "intern",
        "title": "Intern (Catalog & Public Trend Viewer)",
        "short_badge": "Public catalog, promos & non-sensitive trends",
        "summary": (
            "Public product catalog, promotions, product reviews (anonymized), "
            "and non-sensitive revenue/product trends (no unit_cost, margin, inventory, "
            "raw orders, or customer PII)."
        ),
        "allowed_resources": [
            "categories",
            "products (public columns, no unit_cost)",
            "promotions",
            "product_reviews (no customer names)",
            "v_monthly_revenue_trend",
            "v_monthly_product_sales (no gross_profit)",
            "CRM Deals & Leads (PII masked)",
        ],
        "denied_resources": [
            "customers (PII)",
            "payments",
            "product_price_history",
            "warehouses & inventory",
            "orders, order_items, v_sales_summary",
            "audit_logs",
        ],
        "display_id": "intern_01@company.local",
        "avatar_initials": "IN",
    },
    "analyst": {
        "role": "analyst",
        "title": "Analyst (Commercial & Operations Analyst)",
        "short_badge": "Sales analytics, price history & warehouse stock",
        "summary": (
            "Everything in Intern plus commercial analytics, unit costs, gross margins, "
            "price history, warehouse inventory, order line-items, and aggregated customer segments "
            "(no raw customer PII, payments, or audit_logs)."
        ),
        "allowed_resources": [
            "All Intern resources",
            "v_sales_summary (customer_id omitted)",
            "v_monthly_product_sales (full metrics)",
            "product_price_history",
            "warehouses & inventory",
            "orders & order_items (no customer_id)",
            "CRM Deals, Leads & Quotes (analytics)",
        ],
        "denied_resources": [
            "customers (raw PII: emails, names, addresses)",
            "payments (raw transactions/settlements)",
            "audit_logs",
        ],
        "display_id": "analyst_ops@company.local",
        "avatar_initials": "AN",
    },
    "manager": {
        "role": "manager",
        "title": "Manager (Full Business & CRM Manager)",
        "short_badge": "Full access: all 12 tables, 3 views, PII & audit_logs",
        "summary": (
            "Full read/write access across all e-commerce tables, CRM pipelines, customers, "
            "payments, warehouses, inventory, RAG scopes, and RBAC audit_logs."
        ),
        "allowed_resources": [
            "All 12 E-Commerce tables (including customers, payments, audit_logs)",
            "All 3 analytical views (v_sales_summary, v_monthly_product_sales, v_monthly_revenue_trend)",
            "Full CRM Deals, Leads, Contacts, Accounts & Quotes",
            "All RAG vector & SQL scopes",
        ],
        "denied_resources": [],
        "display_id": "manager_lead@company.local",
        "avatar_initials": "MG",
    },
}

DEMO_CREDENTIALS: dict[str, dict[str, Any]] = {
    "intern": {
        "operator_ids": ["intern_01@company.local", "intern_01", "intern"],
        "display_id": "intern_01@company.local",
        "pin_env": "DEMO_PIN_INTERN",
    },
    "analyst": {
        "operator_ids": ["analyst_ops@company.local", "analyst_ops", "analyst"],
        "display_id": "analyst_ops@company.local",
        "pin_env": "DEMO_PIN_ANALYST",
    },
    "manager": {
        "operator_ids": ["manager_lead@company.local", "manager_lead", "manager"],
        "display_id": "manager_lead@company.local",
        "pin_env": "DEMO_PIN_MANAGER",
    },
}


def get_demo_pin(role: str) -> str:
    spec = DEMO_CREDENTIALS.get(validate_role(role))
    if not spec:
        return ""
    return os.getenv(str(spec["pin_env"]), "").strip()


def is_demo_switch_allowed() -> bool:
    return os.getenv("ALLOW_DEMO_SWITCH", "false").strip().lower() == "true"


def get_session_secret() -> str:
    secret = os.getenv("RBAC_SESSION_SECRET", "")
    if not secret:
        raise RuntimeError(
            "Missing RBAC_SESSION_SECRET: set RBAC_SESSION_SECRET in environment or .env (minimum 32 bytes)."
        )
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError(
            "Invalid RBAC_SESSION_SECRET: secret must be at least 32 bytes long."
        )
    return secret


SESSION_SECRET = get_session_secret()


def validate_role(role: str) -> str:
    normalized = (role or "").strip().lower()
    if normalized not in ROLES:
        raise ValueError(f"Unknown role '{role}'. Expected one of: {', '.join(ROLES)}")
    return normalized


@dataclass
class PolicyDecision:
    allowed: bool
    role: str
    action: str
    resource: str
    reason: str
    allowed_doc_types: list[str]
    allowed_schema_relations: list[str]
    projected_columns: list[str]
