from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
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

RAG_DOC_TYPES_BY_ROLE: dict[str, tuple[str, ...]] = {
    "intern": ("product", "promotions", "monthly_sales", "schema"),
    "analyst": ("product", "product_ops", "promotions", "monthly_sales", "customer_segments", "schema"),
    "manager": (
        "product",
        "product_ops",
        "promotions",
        "monthly_sales",
        "customer_segments",
        "customer_pii",
        "payments",
        "schema",
    ),
}

SCHEMA_RELATIONS_BY_ROLE: dict[str, tuple[str, ...]] = {
    "intern": (
        "categories",
        "products",
        "promotions",
        "product_reviews",
        "v_monthly_revenue_trend",
        "v_monthly_product_sales",
    ),
    "analyst": (
        "categories",
        "products",
        "promotions",
        "product_reviews",
        "v_monthly_revenue_trend",
        "v_monthly_product_sales",
        "v_sales_summary",
        "product_price_history",
        "warehouses",
        "inventory",
        "orders",
        "order_items",
    ),
    "manager": (
        "categories",
        "products",
        "promotions",
        "product_reviews",
        "v_monthly_revenue_trend",
        "v_monthly_product_sales",
        "v_sales_summary",
        "product_price_history",
        "warehouses",
        "inventory",
        "orders",
        "order_items",
        "customers",
        "payments",
        "audit_logs",
    ),
}

RESTRICTED_TOPIC_RULES: dict[str, list[tuple[re.Pattern[str], str]]] = {
    "intern": [
        (
            re.compile(r"\b(customer|customers|email|emails|address|addresses|phone|pii|client list|customer segment)\b", re.I),
            "Intern role cannot access customer PII, identities, or customer segment records.",
        ),
        (
            re.compile(r"\b(payment|payments|credit card|debit card|upi|wire transfer|net banking|wallet|settlement|paid_at|amount_paid)\b", re.I),
            "Intern role cannot access payment methods or financial settlement records.",
        ),
        (
            re.compile(r"\b(unit cost|unit_cost|cost price|margin|gross profit|total_gross_profit|profitability|price history|price_history|markdown history)\b", re.I),
            "Intern role cannot access unit costs, profit margins, or internal price history.",
        ),
        (
            re.compile(r"\b(warehouse|warehouses|inventory|stock|stock_on_hand|reorder_point)\b", re.I),
            "Intern role cannot access warehouse locations or inventory stock internals.",
        ),
        (
            re.compile(r"\b(order_items|order items|raw orders|v_sales_summary|sales_summary|line_total|unit_price_at_sale)\b", re.I),
            "Intern role cannot access raw orders, order line items, or granular sales_summary records.",
        ),
        (
            re.compile(r"\b(audit_log|audit_logs|audit log)\b", re.I),
            "Intern role cannot access RBAC audit_logs.",
        ),
    ],
    "analyst": [
        (
            re.compile(r"\b(email|emails|address|addresses|full_name|customer pii|customer list|customer record|customers table|pii|identities)\b", re.I),
            "Analyst role cannot access raw customer PII (names, emails, or addresses).",
        ),
        (
            re.compile(r"\b(payment|payments|credit card|debit card|upi|wire transfer|net banking|wallet|settlement|payment_status|amount_paid|paid_at)\b", re.I),
            "Analyst role cannot access raw payment transaction or settlement details.",
        ),
        (
            re.compile(r"\b(audit_log|audit_logs|audit log)\b", re.I),
            "Analyst role cannot access RBAC audit_logs (manager only).",
        ),
    ],
    "manager": [],
}

SQL_ACCESS_RULES: dict[str, dict[str, Any]] = {
    "public_catalog": {
        "query_id": "public_catalog",
        "title": "Product Catalog & Price Tiers",
        "description": "Products with category and pricing tier (unit_cost hidden from intern).",
        "resource": "products",
        "columns_by_role": {
            "intern": ["sku", "product_name", "category", "brand", "price_tier", "base_price"],
            "analyst": ["product_id", "sku", "product_name", "category", "brand", "price_tier", "base_price", "unit_cost", "base_margin"],
            "manager": ["product_id", "sku", "product_name", "category", "brand", "price_tier", "base_price", "unit_cost", "base_margin", "is_active"],
        },
    },
    "promotions_overview": {
        "query_id": "promotions_overview",
        "title": "Promotional Campaigns",
        "description": "Active and historical promotional discount campaigns.",
        "resource": "promotions",
        "columns_by_role": {
            "intern": ["promo_code", "campaign_name", "discount_pct", "starts_at", "ends_at"],
            "analyst": ["promo_code", "campaign_name", "discount_pct", "starts_at", "ends_at"],
            "manager": ["promo_code", "campaign_name", "discount_pct", "starts_at", "ends_at"],
        },
    },
    "product_reviews_summary": {
        "query_id": "product_reviews_summary",
        "title": "Product Reviews (Verified Purchases)",
        "description": "Recent customer ratings and review titles (customer PII hidden for intern/analyst).",
        "resource": "product_reviews",
        "columns_by_role": {
            "intern": ["sku", "product_name", "rating", "review_title", "reviewed_date"],
            "analyst": ["sku", "product_name", "rating", "review_title", "customer_segment", "reviewed_date"],
            "manager": ["review_id", "sku", "product_name", "customer_name", "rating", "review_title", "reviewed_at"],
        },
    },
    "monthly_revenue_trend": {
        "query_id": "monthly_revenue_trend",
        "title": "Monthly Revenue Trend (9 Months)",
        "description": "Monthly e-commerce sales totals and MoM growth across 2026.",
        "resource": "v_monthly_revenue_trend",
        "columns_by_role": {
            "intern": ["sales_month", "total_orders", "net_merchandise_sales", "avg_order_value"],
            "analyst": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales", "gross_billed_amount", "avg_order_value", "mom_growth_pct"],
            "manager": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales", "gross_billed_amount", "avg_order_value", "prev_month_sales", "mom_growth_pct"],
        },
    },
    "monthly_product_sales": {
        "query_id": "monthly_product_sales",
        "title": "Monthly Product Sales",
        "description": "Per-month product sales (cost/margin columns hidden from intern).",
        "resource": "v_monthly_product_sales",
        "columns_by_role": {
            "intern": ["sales_month", "category_name", "sku", "product_name", "price_tier", "units_sold", "total_revenue"],
            "analyst": ["sales_month", "category_name", "sku", "product_name", "price_tier", "order_count", "units_sold", "avg_selling_price", "total_revenue", "total_gross_profit"],
            "manager": ["sales_month", "category_name", "sku", "product_name", "price_tier", "order_count", "units_sold", "min_selling_price", "avg_selling_price", "max_selling_price", "total_revenue", "total_gross_profit"],
        },
    },
    "sales_summary": {
        "query_id": "sales_summary",
        "title": "Granular Sales Summary View",
        "description": "Line-item commercial sales view (analyst & manager only; customer_id masked for analyst).",
        "resource": "v_sales_summary",
        "columns_by_role": {
            "analyst": ["order_number", "sales_month", "sales_channel", "customer_segment", "customer_country", "warehouse_code", "sku", "product_name", "quantity", "unit_price_at_sale", "net_item_revenue", "gross_profit"],
            "manager": ["order_id", "order_number", "order_date", "customer_id", "customer_segment", "warehouse_code", "promo_code", "sku", "quantity", "unit_price_at_sale", "unit_cost_at_sale", "net_item_revenue", "gross_profit"],
        },
    },
    "price_history": {
        "query_id": "price_history",
        "title": "Product Price History",
        "description": "Internal catalog price revisions and markdown dates (analyst & manager only).",
        "resource": "product_price_history",
        "columns_by_role": {
            "analyst": ["sku", "product_name", "unit_price", "effective_from", "effective_to", "reason"],
            "manager": ["sku", "product_name", "unit_price", "effective_from", "effective_to", "reason"],
        },
    },
    "inventory_levels": {
        "query_id": "inventory_levels",
        "title": "Warehouse Inventory Levels",
        "description": "Stock on hand and reorder thresholds per warehouse (analyst & manager only).",
        "resource": "inventory",
        "columns_by_role": {
            "analyst": ["warehouse_code", "region", "sku", "product_name", "stock_on_hand", "reorder_point"],
            "manager": ["warehouse_code", "region", "sku", "product_name", "stock_on_hand", "reorder_point"],
        },
    },
    "orders_line_items": {
        "query_id": "orders_line_items",
        "title": "Orders & Line Items",
        "description": "Order header and item pricing records (customer_id omitted for analyst).",
        "resource": "orders+order_items",
        "columns_by_role": {
            "analyst": ["order_number", "order_status", "sales_channel", "order_date", "sku", "quantity", "unit_price_at_sale", "item_discount", "line_total"],
            "manager": ["order_id", "order_number", "customer_id", "order_status", "sales_channel", "order_date", "sku", "quantity", "unit_price_at_sale", "unit_cost_at_sale", "item_discount", "line_total"],
        },
    },
    "customer_pii": {
        "query_id": "customer_pii",
        "title": "Customer PII Records",
        "description": "Customer full names, emails, cities, and acquisition channels (manager only).",
        "resource": "customers",
        "columns_by_role": {
            "manager": ["customer_id", "full_name", "email", "segment", "city", "country", "signup_date"],
        },
    },
    "payment_transactions": {
        "query_id": "payment_transactions",
        "title": "Payment Transactions & Settlements",
        "description": "Raw payment methods, statuses, amounts, and settlement timestamps (manager only).",
        "resource": "payments",
        "columns_by_role": {
            "manager": ["payment_id", "order_number", "payment_method", "payment_status", "amount_paid", "paid_at"],
        },
    },
    "audit_logs_view": {
        "query_id": "audit_logs_view",
        "title": "RBAC Audit Logs",
        "description": "PEP allow/deny audit trail (manager only).",
        "resource": "audit_logs",
        "columns_by_role": {
            "manager": ["audit_id", "event_ts", "actor_role", "action", "resource", "decision", "reason", "result_count"],
        },
    },
}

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
SESSION_TTL_SECONDS = 3600 * 8
CAPTCHA_TTL_SECONDS = 300
CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

_CAPTCHA_LOCK = threading.Lock()
_CAPTCHA_STORE: dict[str, tuple[str, int]] = {}


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def sign_payload(payload: dict[str, Any]) -> str:
    secret = get_session_secret()
    body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64u_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{body}.{sig}"


def verify_signed_payload(token: str) -> dict[str, Any]:
    secret = get_session_secret()
    if not token or "." not in token:
        raise ValueError("Invalid token format.")
    body, sig = token.split(".", 1)
    expected = _b64u_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig, expected):
        raise ValueError("Token signature verification failed.")
    payload = json.loads(_b64u_decode(body).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("Token has expired.")
    return payload


def validate_role(role: str) -> str:
    normalized = (role or "").strip().lower()
    if normalized not in ROLES:
        raise ValueError(f"Unknown role '{role}'. Expected one of: {', '.join(ROLES)}")
    return normalized


def _prune_expired_captchas(now: int) -> None:
    expired = [k for k, (_, exp) in _CAPTCHA_STORE.items() if exp < now]
    for k in expired:
        _CAPTCHA_STORE.pop(k, None)


def generate_captcha_challenge() -> dict[str, str]:
    code = "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(6))
    now = int(time.time())
    exp = now + CAPTCHA_TTL_SECONDS
    challenge_id = secrets.token_urlsafe(24)
    with _CAPTCHA_LOCK:
        _prune_expired_captchas(now)
        _CAPTCHA_STORE[challenge_id] = (code, exp)

    token = sign_payload({"kind": "captcha", "jti": challenge_id, "exp": exp})

    chars_svg = []
    for idx, ch in enumerate(code):
        x = 22 + idx * 32
        y = 30 + (secrets.randbelow(9) - 4)
        rot = secrets.randbelow(21) - 10
        chars_svg.append(
            f'<text x="{x}" y="{y}" transform="rotate({rot} {x} {y})" '
            f'font-family="monospace" font-size="22" font-weight="700" fill="#0F172A" letter-spacing="2">{ch}</text>'
        )

    noise_lines = []
    for _ in range(3):
        y1 = 12 + secrets.randbelow(24)
        y2 = 12 + secrets.randbelow(24)
        noise_lines.append(
            f'<line x1="8" y1="{y1}" x2="216" y2="{y2}" stroke="#64748B" stroke-width="1.3" stroke-opacity="0.65" />'
        )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 224 46" width="224" height="46">'
        '<rect width="224" height="46" rx="8" fill="#FEF3C7"/>'
        '<path d="M0 24 Q 56 12, 112 24 T 224 24" fill="none" stroke="#D97706" stroke-width="1.2" opacity="0.45"/>'
        f'{"".join(chars_svg)}{"".join(noise_lines)}</svg>'
    )
    return {"captcha_token": token, "captcha_svg": svg}


def verify_captcha_challenge(captcha_token: str, captcha_input: str) -> None:
    payload = verify_signed_payload(captcha_token or "")
    if payload.get("kind") != "captcha":
        raise ValueError("Invalid CAPTCHA challenge.")
    challenge_id = str(payload.get("jti") or "")
    if not challenge_id:
        raise ValueError("Invalid CAPTCHA challenge.")

    now = int(time.time())
    with _CAPTCHA_LOCK:
        _prune_expired_captchas(now)
        entry = _CAPTCHA_STORE.pop(challenge_id, None)

    if not entry:
        raise ValueError("CAPTCHA challenge expired or already used.")
    expected_code, exp = entry
    if exp < now:
        raise ValueError("CAPTCHA challenge has expired.")

    cap_clean = (captcha_input or "").strip().upper()
    if not cap_clean or not hmac.compare_digest(cap_clean, expected_code):
        raise ValueError("Security verification code (CAPTCHA) does not match.")


def create_session_token(role: str, operator_id: str) -> tuple[str, int]:
    now = int(time.time())
    exp = now + SESSION_TTL_SECONDS
    token = sign_payload({"kind": "session", "sub": operator_id, "role": role, "iat": now, "exp": exp})
    return token, exp


def verify_session_token(token: str) -> dict[str, Any]:
    payload = verify_signed_payload(token)
    if payload.get("kind") != "session":
        raise ValueError("Invalid session token type.")
    role = validate_role(str(payload.get("role", "")))
    return {
        "operator_id": str(payload.get("sub", "")),
        "role": role,
        "expires_at": int(payload.get("exp", 0)),
        "allowed_doc_types": list(RAG_DOC_TYPES_BY_ROLE[role]),
        "allowed_schema_relations": list(SCHEMA_RELATIONS_BY_ROLE[role]),
    }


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


def evaluate_sql_access(role_input: str, query_id: str) -> PolicyDecision:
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


def evaluate_rag_access(role_input: str, query_text: str, requested_doc_type: str | None = None) -> PolicyDecision:
    role = validate_role(role_input)
    allowed_docs = list(RAG_DOC_TYPES_BY_ROLE[role])
    allowed_relations = list(SCHEMA_RELATIONS_BY_ROLE[role])

    if requested_doc_type and requested_doc_type not in allowed_docs:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="rag_query",
            resource=f"rag_chunks:{requested_doc_type}",
            reason=f"Role '{role}' cannot query restricted RAG doc_type '{requested_doc_type}'.",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    for pattern, reason in RESTRICTED_TOPIC_RULES[role]:
        if pattern.search(query_text):
            return PolicyDecision(
                allowed=False,
                role=role,
                action="rag_query",
                resource=f"rag_chunks:{requested_doc_type or 'all'}",
                reason=reason,
                allowed_doc_types=[],
                allowed_schema_relations=[],
                projected_columns=[],
            )

    return PolicyDecision(
        allowed=True,
        role=role,
        action="rag_query",
        resource=f"rag_chunks:{requested_doc_type or f'{role}_scope'}",
        reason=f"Role '{role}' permitted to search doc_types=[{', '.join(allowed_docs)}].",
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=allowed_relations,
        projected_columns=[],
    )


CRM_PERMISSIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "rbac_matrix": {"read": ("intern", "analyst", "manager")},
    "audit_logs": {"read": ("manager",)},
    "dashboard": {"read": ("intern", "analyst", "manager")},
    "search": {"read": ("intern", "analyst", "manager")},
    "deals": {
        "read": ("intern", "analyst", "manager"),
        "create": ("analyst", "manager"),
        "update": ("analyst", "manager"),
        "delete": ("manager",),
    },
    "pipelines": {
        "read": ("intern", "analyst", "manager"),
        "create": ("manager",),
        "update": ("manager",),
    },
    "leads": {
        "read": ("intern", "analyst", "manager"),
        "create": ("analyst", "manager"),
        "update": ("analyst", "manager"),
        "convert": ("analyst", "manager"),
        "delete": ("manager",),
    },
    "contacts": {
        "read": ("intern", "analyst", "manager"),
        "create": ("manager",),
        "update": ("manager",),
        "delete": ("manager",),
    },
    "accounts": {
        "read": ("intern", "analyst", "manager"),
        "create": ("analyst", "manager"),
        "delete": ("manager",),
    },
    "activities": {
        "read": ("intern", "analyst", "manager"),
        "create": ("analyst", "manager"),
        "update": ("analyst", "manager"),
        "delete": ("manager",),
    },
    "products": {
        "read": ("intern", "analyst", "manager"),
        "create": ("manager",),
    },
    "quotes": {
        "read": ("analyst", "manager"),
        "create": ("analyst", "manager"),
        "update": ("analyst", "manager"),
        "delete": ("manager",),
    },
    "attributes": {
        "read": ("intern", "analyst", "manager"),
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
    sql_templates = []
    for qid, rule in SQL_ACCESS_RULES.items():
        access_by_role = {}
        for role in ROLES:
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
