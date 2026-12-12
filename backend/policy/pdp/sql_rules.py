"""SQL template access and column-projection PDP rules."""
from __future__ import annotations

from typing import Any

from .rag_rules import RAG_DOC_TYPES_BY_ROLE, SCHEMA_RELATIONS_BY_ROLE
from .roles import PolicyDecision, validate_role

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
