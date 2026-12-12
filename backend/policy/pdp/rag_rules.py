"""RAG document-type, schema-relation, restricted-topic, and output PDP rules."""
from __future__ import annotations

import re
from typing import Any

from .roles import ROLES, PolicyDecision, validate_role

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_MASKED_DOMAIN_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]*\*+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?|\d{3}[\s.-])\d{3,4}[\s.-]?\d{4}(?!\d)"
    r"|(?<!\d)\+\d{10,14}(?!\d)"
)

CRM_OUTPUT_TABLE_RULES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "crm_leads": ("leads", "read", ("name", "company", "status", "estimated_value", "email")),
    "crm_deals": ("deals", "read", ("title", "account_name", "stage", "value")),
}

OUTPUT_RESTRICTED_PATTERNS: dict[str, list[tuple[re.Pattern[str], str]]] = {
    "intern": [
        (
            re.compile(
                r"\b(unit_cost|unit cost|cost_price|cost price|base_margin|gross_profit|total_gross_profit|"
                r"gross margin|profit margin|price_history|product_price_history|old_price|new_price|markdown history)\b",
                re.I,
            ),
            "Intern output cannot expose unit costs, profit margins, or price history.",
        ),
        (
            re.compile(r"\b(stock_on_hand|reorder_point|warehouse_code|warehouses table|inventory table)\b", re.I),
            "Intern output cannot expose warehouse inventory or stock levels.",
        ),
        (
            re.compile(
                r"\b(ecom_customers|ecom_payments|payment_method|payment_status|amount_paid|paid_at|"
                r"payment settlement|settlements?)\b",
                re.I,
            ),
            "Intern output cannot expose customer or payment settlement internals.",
        ),
        (
            re.compile(
                r"\b(v_sales_summary|order_items|line_total|unit_price_at_sale|audit_logs|audit_log)\b",
                re.I,
            ),
            "Intern output cannot expose granular order line items or audit logs.",
        ),
        (
            re.compile(r"\b(customer_pii|product_ops|customer_segments)\b", re.I),
            "Intern output cannot expose restricted document scopes.",
        ),
    ],
    "analyst": [
        (
            re.compile(
                r"\b(ecom_customers|ecom_payments|payment_method|payment_status|amount_paid|paid_at|"
                r"customer_pii|full_name)\b",
                re.I,
            ),
            "Analyst output cannot expose customer PII or payment settlement internals.",
        ),
        (
            re.compile(r"\b(audit_logs|audit_log)\b", re.I),
            "Analyst output cannot expose RBAC audit logs.",
        ),
    ],
    "manager": [],
}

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


def _check_text_against_output_policy(role: str, text: str, surface: str) -> str | None:
    if not text:
        return None
    if role != "manager":
        if _EMAIL_RE.search(text):
            return f"Role '{role}' output blocked: unmasked email address detected in {surface}."
        if _PHONE_RE.search(text):
            return f"Role '{role}' output blocked: unmasked phone number detected in {surface}."
    if role == "intern" and _MASKED_DOMAIN_EMAIL_RE.search(text):
        return f"Role 'intern' output blocked: email domain detected in {surface}."
    for pattern, reason in OUTPUT_RESTRICTED_PATTERNS[role]:
        if pattern.search(text):
            return f"{reason} (detected in {surface})."
    return None


def evaluate_rag_output(
    role_input: str,
    *,
    answer: str = "",
    table: dict[str, Any] | None = None,
    hits: list[dict[str, Any]] | None = None,
) -> PolicyDecision:
    role = validate_role(role_input)
    allowed_docs = list(RAG_DOC_TYPES_BY_ROLE[role])
    allowed_relations = list(SCHEMA_RELATIONS_BY_ROLE[role])

    def _deny(resource: str, reason: str) -> PolicyDecision:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="output_check",
            resource=resource,
            reason=reason,
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    if answer:
        if not isinstance(answer, str):
            return _deny("output:answer", "Invalid answer payload type.")
        violation = _check_text_against_output_policy(role, answer, "answer")
        if violation:
            return _deny("output:answer", violation)

    if hits is not None:
        if not isinstance(hits, list):
            return _deny("output:hits", "Invalid hits payload type.")
        allowed_doc_set = set(allowed_docs)
        allowed_rel_set = set(allowed_relations)
        for idx, hit in enumerate(hits):
            if not isinstance(hit, dict):
                return _deny("output:hits", f"Malformed RAG hit at index {idx}.")
            doc_type = hit.get("doc_type")
            if not doc_type or doc_type not in allowed_doc_set:
                return _deny(
                    f"rag_chunks:{doc_type or 'unknown'}",
                    f"Role '{role}' cannot receive RAG hit of doc_type '{doc_type}'.",
                )
            if doc_type == "schema":
                source_table = hit.get("source_table")
                if not source_table or source_table not in allowed_rel_set:
                    return _deny(
                        f"rag_chunks:schema:{source_table or 'unknown'}",
                        f"Role '{role}' cannot receive schema hit for relation '{source_table}'.",
                    )
            content = hit.get("content")
            if content:
                violation = _check_text_against_output_policy(role, str(content), f"hit[{idx}]")
                if violation:
                    return _deny(f"rag_chunks:{doc_type}", violation)

    if table is not None:
        if not isinstance(table, dict):
            return _deny("output:table", "Invalid table payload type.")
        query_id = str(table.get("query_id") or "").strip()
        columns = table.get("columns")
        rows = table.get("rows")
        if not query_id or not isinstance(columns, list) or not isinstance(rows, list):
            return _deny("output:table", "Malformed output table structure.")

        if query_id in CRM_OUTPUT_TABLE_RULES:
            from .crm_rules import evaluate_crm_access

            crm_resource, crm_action, crm_allowed_cols = CRM_OUTPUT_TABLE_RULES[query_id]
            crm_decision = evaluate_crm_access(role, crm_resource, crm_action)
            if not crm_decision.allowed:
                return _deny(f"crm:{crm_resource}", crm_decision.reason)
            allowed_col_set = set(crm_allowed_cols)
        else:
            from .sql_rules import SQL_ACCESS_RULES, evaluate_sql_access

            if query_id not in SQL_ACCESS_RULES:
                return _deny(f"sql_query:{query_id}", f"Unknown output table '{query_id}' rejected by PDP.")
            sql_decision = evaluate_sql_access(role, query_id)
            if not sql_decision.allowed:
                return _deny(sql_decision.resource, sql_decision.reason)
            allowed_col_set = set(sql_decision.projected_columns)

        if not columns or not set(columns).issubset(allowed_col_set):
            return _deny(
                f"table:{query_id}",
                f"Role '{role}' output table '{query_id}' contains unauthorized columns.",
            )
        for r_idx, row in enumerate(rows):
            if not isinstance(row, dict):
                return _deny(f"table:{query_id}", f"Malformed row {r_idx} in output table '{query_id}'.")
            extra_cols = set(row.keys()) - allowed_col_set
            if extra_cols:
                return _deny(
                    f"table:{query_id}",
                    f"Role '{role}' output table '{query_id}' row contains unauthorized columns: {', '.join(sorted(extra_cols))}.",
                )
            for col_name, cell_val in row.items():
                if cell_val is not None:
                    violation = _check_text_against_output_policy(role, str(cell_val), f"table:{query_id}.{col_name}")
                    if violation:
                        return _deny(f"table:{query_id}", violation)

    return PolicyDecision(
        allowed=True,
        role=role,
        action="output_check",
        resource=f"output:{role}",
        reason=f"Output validated against PDP rules for role '{role}'.",
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=allowed_relations,
        projected_columns=[],
    )


CUSTOMER_PAYMENT_SOURCE_TABLES: frozenset[str] = frozenset(
    {
        "ecom_customers",
        "ecom_customers+ecom_orders",
        "ecom_payments",
        "customers",
        "payments",
        "contacts",
        "leads",
        "accounts",
        "quotes",
    }
)

DOC_TYPE_SENSITIVITY: dict[str, str] = {
    "product": "public",
    "promotions": "public",
    "monthly_sales": "public",
    "schema": "role_filtered",
    "product_ops": "internal_ops",
    "customer_segments": "restricted_analytics",
    "customer_pii": "restricted_pii",
    "payments": "restricted_financial",
}


def evaluate_ingestion_document(role_input: str, doc_type: str, source_table: str) -> PolicyDecision:
    """PDP decision for ingesting a document: denies non-manager roles and ensures customer/payment data never enters intern doc_types."""
    role = validate_role(role_input)
    from .crm_rules import evaluate_crm_access

    exec_decision = evaluate_crm_access(role, "rag_reindex", "execute")
    if not exec_decision.allowed:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="rag_ingest_doc",
            resource=f"rag_chunks:{doc_type}:{source_table}",
            reason=exec_decision.reason,
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    if doc_type not in DOC_TYPE_SENSITIVITY or doc_type not in RAG_DOC_TYPES_BY_ROLE["manager"]:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="rag_ingest_doc",
            resource=f"rag_chunks:{doc_type}:{source_table}",
            reason=f"Unknown or unpermitted ingestion doc_type '{doc_type}'.",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    allowed_roles = [r for r in ROLES if doc_type in RAG_DOC_TYPES_BY_ROLE[r]]
    src_norm = (source_table or "").strip().lower()
    is_customer_or_payment_source = src_norm in CUSTOMER_PAYMENT_SOURCE_TABLES or any(
        tok in src_norm for tok in ("customer", "payment", "contact", "lead", "account", "quote")
    )
    if is_customer_or_payment_source and "intern" in allowed_roles:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="rag_ingest_doc",
            resource=f"rag_chunks:{doc_type}:{source_table}",
            reason=(
                f"PDP blocked ingestion: customer/payment source '{source_table}' "
                f"cannot use intern-accessible doc_type '{doc_type}'."
            ),
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    return PolicyDecision(
        allowed=True,
        role=role,
        action="rag_ingest_doc",
        resource=f"rag_chunks:{doc_type}:{source_table}",
        reason=f"Authorized ingestion for doc_type='{doc_type}' (allowed_roles={','.join(allowed_roles)}).",
        allowed_doc_types=[doc_type],
        allowed_schema_relations=list(SCHEMA_RELATIONS_BY_ROLE[role]),
        projected_columns=[],
    )
