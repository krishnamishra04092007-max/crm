"""RAG document-type, schema-relation, and restricted-topic PDP rules."""
from __future__ import annotations

import re

from .roles import PolicyDecision, validate_role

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
