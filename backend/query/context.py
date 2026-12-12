"""SQL templates, projected SQL builder, CRM context queries, and deterministic fallback synthesis."""
from __future__ import annotations

import re
from typing import Any

from ..db.client import get_connection, rows_to_dicts

SQL_TEMPLATES: dict[str, dict[str, Any]] = {
    "public_catalog": {
        "query_id": "public_catalog",
        "title": "Product Catalog & Price Tiers",
        "description": "Products with category and pricing tier (unit_cost hidden from intern).",
        "resource": "products",
        "from_clause": "ecom_products p JOIN ecom_categories c ON c.category_id = p.category_id",
        "where_clause": "",
        "order_by": "p.base_price DESC",
        "default_limit": 36,
        "columns_by_role": {
            "intern": [
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("c.name", "category"),
                ("p.brand", "brand"),
                ("p.price_tier", "price_tier"),
                ("p.base_price", "base_price"),
            ],
            "analyst": [
                ("p.product_id", "product_id"),
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("c.name", "category"),
                ("p.brand", "brand"),
                ("p.price_tier", "price_tier"),
                ("p.base_price", "base_price"),
                ("p.unit_cost", "unit_cost"),
                ("ROUND(p.base_price - p.unit_cost, 2)", "base_margin"),
            ],
            "manager": [
                ("p.product_id", "product_id"),
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("c.name", "category"),
                ("p.brand", "brand"),
                ("p.price_tier", "price_tier"),
                ("p.base_price", "base_price"),
                ("p.unit_cost", "unit_cost"),
                ("ROUND(p.base_price - p.unit_cost, 2)", "base_margin"),
                ("p.is_active", "is_active"),
            ],
        },
    },
    "promotions_overview": {
        "query_id": "promotions_overview",
        "title": "Promotional Campaigns",
        "description": "Active and historical promotional discount campaigns.",
        "resource": "promotions",
        "from_clause": "ecom_promotions pr",
        "where_clause": "",
        "order_by": "pr.starts_at ASC",
        "default_limit": 20,
        "columns_by_role": {
            "intern": [
                ("pr.promo_code", "promo_code"),
                ("pr.campaign_name", "campaign_name"),
                ("pr.discount_pct", "discount_pct"),
                ("pr.starts_at", "starts_at"),
                ("pr.ends_at", "ends_at"),
            ],
            "analyst": [
                ("pr.promo_code", "promo_code"),
                ("pr.campaign_name", "campaign_name"),
                ("pr.discount_pct", "discount_pct"),
                ("pr.starts_at", "starts_at"),
                ("pr.ends_at", "ends_at"),
            ],
            "manager": [
                ("pr.promo_code", "promo_code"),
                ("pr.campaign_name", "campaign_name"),
                ("pr.discount_pct", "discount_pct"),
                ("pr.starts_at", "starts_at"),
                ("pr.ends_at", "ends_at"),
            ],
        },
    },
    "product_reviews_summary": {
        "query_id": "product_reviews_summary",
        "title": "Product Reviews (Verified Purchases)",
        "description": "Recent customer ratings and review titles (customer PII hidden for intern/analyst).",
        "resource": "product_reviews",
        "from_clause": (
            "ecom_product_reviews r JOIN ecom_products p ON p.product_id = r.product_id "
            "JOIN ecom_customers c ON c.customer_id = r.customer_id"
        ),
        "where_clause": "",
        "order_by": "r.reviewed_at DESC",
        "default_limit": 25,
        "columns_by_role": {
            "intern": [
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("r.rating", "rating"),
                ("r.review_title", "review_title"),
                ("substr(r.reviewed_at, 1, 10)", "reviewed_date"),
            ],
            "analyst": [
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("r.rating", "rating"),
                ("r.review_title", "review_title"),
                ("c.segment", "customer_segment"),
                ("substr(r.reviewed_at, 1, 10)", "reviewed_date"),
            ],
            "manager": [
                ("r.review_id", "review_id"),
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("c.full_name", "customer_name"),
                ("r.rating", "rating"),
                ("r.review_title", "review_title"),
                ("r.reviewed_at", "reviewed_at"),
            ],
        },
    },
    "monthly_revenue_trend": {
        "query_id": "monthly_revenue_trend",
        "title": "Monthly Revenue Trend (9 Months)",
        "description": "Monthly e-commerce sales totals and MoM growth across 2026.",
        "resource": "v_monthly_revenue_trend",
        "from_clause": "v_monthly_revenue_trend m",
        "where_clause": "",
        "order_by": "m.sales_month ASC",
        "default_limit": 12,
        "columns_by_role": {
            "intern": [
                ("m.sales_month", "sales_month"),
                ("m.total_orders", "total_orders"),
                ("m.net_merchandise_sales", "net_merchandise_sales"),
                ("m.avg_order_value", "avg_order_value"),
            ],
            "analyst": [
                ("m.sales_month", "sales_month"),
                ("m.total_orders", "total_orders"),
                ("m.unique_customers", "unique_customers"),
                ("m.net_merchandise_sales", "net_merchandise_sales"),
                ("m.gross_billed_amount", "gross_billed_amount"),
                ("m.avg_order_value", "avg_order_value"),
                ("m.mom_growth_pct", "mom_growth_pct"),
            ],
            "manager": [
                ("m.sales_month", "sales_month"),
                ("m.total_orders", "total_orders"),
                ("m.unique_customers", "unique_customers"),
                ("m.net_merchandise_sales", "net_merchandise_sales"),
                ("m.gross_billed_amount", "gross_billed_amount"),
                ("m.avg_order_value", "avg_order_value"),
                ("m.prev_month_sales", "prev_month_sales"),
                ("m.mom_growth_pct", "mom_growth_pct"),
            ],
        },
    },
    "monthly_product_sales": {
        "query_id": "monthly_product_sales",
        "title": "Monthly Product Sales",
        "description": "Per-month product sales (cost/margin columns hidden from intern).",
        "resource": "v_monthly_product_sales",
        "from_clause": "v_monthly_product_sales mp",
        "where_clause": "",
        "order_by": "mp.sales_month DESC, mp.total_revenue DESC",
        "default_limit": 30,
        "columns_by_role": {
            "intern": [
                ("mp.sales_month", "sales_month"),
                ("mp.category_name", "category_name"),
                ("mp.sku", "sku"),
                ("mp.product_name", "product_name"),
                ("mp.price_tier", "price_tier"),
                ("mp.units_sold", "units_sold"),
                ("mp.total_revenue", "total_revenue"),
            ],
            "analyst": [
                ("mp.sales_month", "sales_month"),
                ("mp.category_name", "category_name"),
                ("mp.sku", "sku"),
                ("mp.product_name", "product_name"),
                ("mp.price_tier", "price_tier"),
                ("mp.order_count", "order_count"),
                ("mp.units_sold", "units_sold"),
                ("mp.avg_selling_price", "avg_selling_price"),
                ("mp.total_revenue", "total_revenue"),
                ("mp.total_gross_profit", "total_gross_profit"),
            ],
            "manager": [
                ("mp.sales_month", "sales_month"),
                ("mp.category_name", "category_name"),
                ("mp.sku", "sku"),
                ("mp.product_name", "product_name"),
                ("mp.price_tier", "price_tier"),
                ("mp.order_count", "order_count"),
                ("mp.units_sold", "units_sold"),
                ("mp.min_selling_price", "min_selling_price"),
                ("mp.avg_selling_price", "avg_selling_price"),
                ("mp.max_selling_price", "max_selling_price"),
                ("mp.total_revenue", "total_revenue"),
                ("mp.total_gross_profit", "total_gross_profit"),
            ],
        },
    },
    "sales_summary": {
        "query_id": "sales_summary",
        "title": "Granular Sales Summary View",
        "description": "Line-item commercial sales view (analyst & manager only; customer_id masked for analyst).",
        "resource": "v_sales_summary",
        "from_clause": "v_sales_summary vs",
        "where_clause": "",
        "order_by": "vs.order_date DESC",
        "default_limit": 25,
        "columns_by_role": {
            "analyst": [
                ("vs.order_number", "order_number"),
                ("vs.sales_month", "sales_month"),
                ("vs.sales_channel", "sales_channel"),
                ("vs.customer_segment", "customer_segment"),
                ("vs.customer_country", "customer_country"),
                ("vs.warehouse_code", "warehouse_code"),
                ("vs.sku", "sku"),
                ("vs.product_name", "product_name"),
                ("vs.quantity", "quantity"),
                ("vs.unit_price_at_sale", "unit_price_at_sale"),
                ("vs.net_item_revenue", "net_item_revenue"),
                ("vs.gross_profit", "gross_profit"),
            ],
            "manager": [
                ("vs.order_id", "order_id"),
                ("vs.order_number", "order_number"),
                ("vs.order_date", "order_date"),
                ("vs.customer_id", "customer_id"),
                ("vs.customer_segment", "customer_segment"),
                ("vs.warehouse_code", "warehouse_code"),
                ("vs.promo_code", "promo_code"),
                ("vs.sku", "sku"),
                ("vs.quantity", "quantity"),
                ("vs.unit_price_at_sale", "unit_price_at_sale"),
                ("vs.unit_cost_at_sale", "unit_cost_at_sale"),
                ("vs.net_item_revenue", "net_item_revenue"),
                ("vs.gross_profit", "gross_profit"),
            ],
        },
    },
    "price_history": {
        "query_id": "price_history",
        "title": "Product Price History",
        "description": "Internal catalog price revisions and markdown dates (analyst & manager only).",
        "resource": "product_price_history",
        "from_clause": "ecom_price_history ph JOIN ecom_products p ON p.product_id = ph.product_id",
        "where_clause": "",
        "order_by": "ph.effective_from DESC, p.sku ASC",
        "default_limit": 40,
        "columns_by_role": {
            "analyst": [
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("ph.unit_price", "unit_price"),
                ("ph.effective_from", "effective_from"),
                ("ph.effective_to", "effective_to"),
                ("ph.reason", "reason"),
            ],
            "manager": [
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("ph.unit_price", "unit_price"),
                ("ph.effective_from", "effective_from"),
                ("ph.effective_to", "effective_to"),
                ("ph.reason", "reason"),
            ],
        },
    },
    "inventory_levels": {
        "query_id": "inventory_levels",
        "title": "Warehouse Inventory Levels",
        "description": "Stock on hand and reorder thresholds per warehouse (analyst & manager only).",
        "resource": "inventory",
        "from_clause": (
            "ecom_inventory i JOIN ecom_warehouses w ON w.warehouse_id = i.warehouse_id "
            "JOIN ecom_products p ON p.product_id = i.product_id"
        ),
        "where_clause": "",
        "order_by": "i.stock_on_hand ASC",
        "default_limit": 36,
        "columns_by_role": {
            "analyst": [
                ("w.code", "warehouse_code"),
                ("w.region", "region"),
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("i.stock_on_hand", "stock_on_hand"),
                ("i.reorder_point", "reorder_point"),
            ],
            "manager": [
                ("w.code", "warehouse_code"),
                ("w.region", "region"),
                ("p.sku", "sku"),
                ("p.name", "product_name"),
                ("i.stock_on_hand", "stock_on_hand"),
                ("i.reorder_point", "reorder_point"),
            ],
        },
    },
    "orders_line_items": {
        "query_id": "orders_line_items",
        "title": "Orders & Line Items",
        "description": "Order header and item pricing records (customer_id omitted for analyst).",
        "resource": "orders+order_items",
        "from_clause": (
            "ecom_order_items oi JOIN ecom_orders o ON o.order_id = oi.order_id "
            "JOIN ecom_products p ON p.product_id = oi.product_id"
        ),
        "where_clause": "",
        "order_by": "o.order_date DESC, oi.order_item_id DESC",
        "default_limit": 30,
        "columns_by_role": {
            "analyst": [
                ("o.order_number", "order_number"),
                ("o.order_status", "order_status"),
                ("o.sales_channel", "sales_channel"),
                ("substr(o.order_date, 1, 10)", "order_date"),
                ("p.sku", "sku"),
                ("oi.quantity", "quantity"),
                ("oi.unit_price_at_sale", "unit_price_at_sale"),
                ("oi.item_discount", "item_discount"),
                ("oi.line_total", "line_total"),
            ],
            "manager": [
                ("o.order_id", "order_id"),
                ("o.order_number", "order_number"),
                ("o.customer_id", "customer_id"),
                ("o.order_status", "order_status"),
                ("o.sales_channel", "sales_channel"),
                ("o.order_date", "order_date"),
                ("p.sku", "sku"),
                ("oi.quantity", "quantity"),
                ("oi.unit_price_at_sale", "unit_price_at_sale"),
                ("oi.unit_cost_at_sale", "unit_cost_at_sale"),
                ("oi.item_discount", "item_discount"),
                ("oi.line_total", "line_total"),
            ],
        },
    },
    "customer_pii": {
        "query_id": "customer_pii",
        "title": "Customer PII Records",
        "description": "Customer full names, emails, cities, and acquisition channels (manager only).",
        "resource": "customers",
        "from_clause": "ecom_customers c",
        "where_clause": "",
        "order_by": "c.customer_id ASC",
        "default_limit": 30,
        "columns_by_role": {
            "manager": [
                ("c.customer_id", "customer_id"),
                ("c.full_name", "full_name"),
                ("c.email", "email"),
                ("c.segment", "segment"),
                ("c.city", "city"),
                ("c.country", "country"),
                ("c.signup_date", "signup_date"),
            ],
        },
    },
    "payment_transactions": {
        "query_id": "payment_transactions",
        "title": "Payment Transactions & Settlements",
        "description": "Raw payment methods, statuses, amounts, and settlement timestamps (manager only).",
        "resource": "payments",
        "from_clause": "ecom_payments pay JOIN ecom_orders o ON o.order_id = pay.order_id",
        "where_clause": "",
        "order_by": "pay.payment_id DESC",
        "default_limit": 30,
        "columns_by_role": {
            "manager": [
                ("pay.payment_id", "payment_id"),
                ("o.order_number", "order_number"),
                ("pay.payment_method", "payment_method"),
                ("pay.payment_status", "payment_status"),
                ("pay.amount_paid", "amount_paid"),
                ("pay.paid_at", "paid_at"),
            ],
        },
    },
    "audit_logs_view": {
        "query_id": "audit_logs_view",
        "title": "RBAC Audit Logs",
        "description": "PEP allow/deny audit trail (manager only).",
        "resource": "audit_logs",
        "from_clause": "audit_logs a",
        "where_clause": "",
        "order_by": "a.event_ts DESC, a.audit_id DESC",
        "default_limit": 50,
        "columns_by_role": {
            "manager": [
                ("a.audit_id", "audit_id"),
                ("a.event_ts", "event_ts"),
                ("a.actor_role", "actor_role"),
                ("a.action", "action"),
                ("a.resource", "resource"),
                ("a.decision", "decision"),
                ("a.reason", "reason"),
                ("a.result_count", "result_count"),
            ],
        },
    },
}


def build_projected_sql(role: str, query_id: str, limit: int | None = None) -> tuple[str, list[str]]:
    tmpl = SQL_TEMPLATES[query_id]
    cols = tmpl["columns_by_role"][role]
    select_exprs = ", ".join(f"{expr} AS {alias}" for expr, alias in cols)
    columns = [alias for _, alias in cols]
    row_limit = max(1, min(int(limit), 200)) if limit else tmpl["default_limit"]
    where_sql = f" WHERE {tmpl['where_clause']}" if tmpl["where_clause"] else ""
    sql = f"SELECT {select_exprs} FROM {tmpl['from_clause']}{where_sql} ORDER BY {tmpl['order_by']} LIMIT {row_limit}"
    return sql, columns


def match_sql_template_for_question(q_lower: str) -> str | None:
    if re.search(r"monthly revenue|revenue trend|sales trend|mom growth|gross billed|average order|aov|\brevenue\b|\bsales\b", q_lower):
        return "monthly_revenue_trend"
    if re.search(r"top product|best selling|units sold|product sales|monthly product", q_lower):
        return "monthly_product_sales"
    if re.search(r"promo|promotion|discount|campaign|coupon", q_lower):
        return "promotions_overview"
    if re.search(r"inventory|stock|warehouse|reorder", q_lower):
        return "inventory_levels"
    if re.search(r"price history|markdown|revision|price change", q_lower):
        return "price_history"
    if re.search(r"review|rating|feedback|stars", q_lower):
        return "product_reviews_summary"
    if re.search(r"customer|email|pii|buyer|phone|address", q_lower):
        return "customer_pii"
    if re.search(r"payment|settlement|upi|wire|card|refund|paid", q_lower):
        return "payment_transactions"
    if re.search(r"audit|access log|security log|denied log", q_lower):
        return "audit_logs_view"
    if re.search(
        r"product|catalog|sku|margin|unit cost|price tier|brand|category|espresso|coffee|laptop|audio|headphone|chair|desk|kitchen|electronics",
        q_lower,
    ):
        return "public_catalog"
    if re.search(r"order|orders|line item|fulfillment|shipment|shipped", q_lower):
        return "orders_line_items"
    return None


def _mask_email_value(email: str | None, role: str) -> str:
    if not email:
        return "—"
    if role == "manager":
        return email
    parts = email.split("@")
    if len(parts) != 2:
        return "[masked]"
    return f"{parts[0][:2]}***@{parts[1]}"


def _usd(val: float) -> str:
    return f"${val:,.0f}" if val == int(val) else f"${val:,.2f}"


def query_crm_context_for_question(role: str, q_lower: str) -> tuple[dict[str, Any] | None, str]:
    conn = get_connection()
    try:
        if re.search(r"\b(lead|leads|convert|inbound|prospect)\b", q_lower):
            raw_leads = rows_to_dicts(
                conn.execute(
                    """
                    SELECT TRIM(first_name || ' ' || last_name) AS name, title, company, email, source, status,
                           ROUND(estimated_value, 2) AS estimated_value
                    FROM leads ORDER BY estimated_value DESC LIMIT 6
                    """
                ).fetchall()
            )
            rows = [
                {
                    "name": l["name"] or l["title"],
                    "company": l["company"] or "—",
                    "status": l["status"],
                    "estimated_value": l["estimated_value"],
                    "email": (l["email"] or "—") if role == "manager" else _mask_email_value(l["email"], role),
                }
                for l in raw_leads
            ]
            open_cnt = sum(1 for l in raw_leads if l["status"] != "Converted")
            total_est = sum(float(l["estimated_value"] or 0) for l in raw_leads)
            top_name = (raw_leads[0]["name"] or raw_leads[0]["title"]) if raw_leads else "N/A"
            top_comp = (raw_leads[0]["company"] or "Independent") if raw_leads else "N/A"
            top_val = float(raw_leads[0]["estimated_value"] or 0) if raw_leads else 0.0
            summary = (
                f"There are {len(raw_leads)} B2B leads ({open_cnt} active/unconverted) worth {_usd(total_est)} "
                f"in estimated pipeline value. Top lead: {top_name} ({top_comp}) at {_usd(top_val)}."
            )
            return (
                {
                    "query_id": "crm_leads",
                    "title": "CRM Leads Pipeline",
                    "columns": ["name", "company", "status", "estimated_value"],
                    "rows": rows,
                },
                summary,
            )

        if re.search(r"\b(deal|deals|pipeline|rotting|kanban|won|stage|quote|quotes|account|accounts)\b", q_lower):
            deals = rows_to_dicts(
                conn.execute(
                    """
                    SELECT d.title, COALESCE(a.name, 'Direct') AS account_name, ps.name AS stage,
                           ROUND(d.value, 2) AS value, d.probability,
                           CAST(julianday('now') - julianday(d.stage_entered_at) AS INTEGER) AS days_in_stage,
                           p.rotting_days, ps.is_won, ps.is_lost
                    FROM deals d
                    JOIN pipelines p ON p.id = d.pipeline_id
                    JOIN pipeline_stages ps ON ps.id = d.stage_id
                    LEFT JOIN accounts a ON a.id = d.account_id
                    ORDER BY d.value DESC
                    LIMIT 8
                    """
                ).fetchall()
            )
            open_deals = [d for d in deals if not d["is_won"] and not d["is_lost"]]
            rotting_deals = [
                d for d in open_deals if int(d["rotting_days"] or 0) > 0 and int(d["days_in_stage"] or 0) >= int(d["rotting_days"] or 0)
            ]
            total_open_val = sum(float(d["value"] or 0) for d in open_deals)
            rotting_note = (
                f", with {len(rotting_deals)} deal(s) flagged as rotting ({', '.join(d['title'] for d in rotting_deals)})"
                if rotting_deals
                else " and no deals currently past their stage rotting threshold"
            )
            top_deal = open_deals[0] if open_deals else (deals[0] if deals else None)
            top_deal_str = f"{top_deal['title']} ({_usd(float(top_deal['value'] or 0))})" if top_deal else "N/A"
            summary = (
                f"Currently we have {len(open_deals)} open wholesale/B2B deals totaling {_usd(total_open_val)}"
                f"{rotting_note}. Largest open deal: {top_deal_str}."
            )
            return (
                {
                    "query_id": "crm_deals",
                    "title": "B2B CRM Deals Pipeline",
                    "columns": ["title", "account_name", "stage", "value"],
                    "rows": [
                        {
                            "title": d["title"],
                            "account_name": d["account_name"],
                            "stage": d["stage"],
                            "value": d["value"],
                        }
                        for d in deals[:6]
                    ],
                },
                summary,
            )
    finally:
        conn.close()

    return None, ""


def synthesize_natural_answer(
    *,
    role: str,
    question: str,
    table_data: dict[str, Any] | None,
    hits: list[dict[str, Any]],
    crm_summary: str,
    crm_open_deals: dict[str, Any],
) -> str:
    if crm_summary:
        return crm_summary

    q_lower = question.lower()
    if table_data and table_data.get("rows"):
        rows = table_data["rows"]
        qid = table_data["query_id"]

        if qid == "monthly_revenue_trend":
            total_orders = sum(int(r.get("total_orders") or 0) for r in rows)
            total_sales = sum(float(r.get("net_merchandise_sales") or 0) for r in rows)
            latest = rows[-1]
            peak = max(rows, key=lambda r: float(r.get("net_merchandise_sales") or 0))
            parts = [
                f"Across the {len(rows)} months shown above, net merchandise sales totaled ${round(total_sales):,} across {total_orders:,} orders.",
                (
                    f"The peak month shown is {str(peak['sales_month'])[:7]} (${float(peak.get('net_merchandise_sales') or 0):,.2f} from {peak['total_orders']} orders), "
                    f"and the latest shown month ({str(latest['sales_month'])[:7]}) generated ${float(latest.get('net_merchandise_sales') or 0):,.2f} "
                    f"with an average order value of ${float(latest.get('avg_order_value') or 0):.2f}."
                ),
            ]
            if hits and re.search(r"catalog|product", q_lower):
                parts.append(f"From the catalog: {hits[0]['content']}")
            return "\n\n".join(parts)

        if qid == "public_catalog":
            top = []
            for r in rows[:3]:
                margin_note = f" (margin ${float(r['base_margin']):.2f})" if "base_margin" in r and r["base_margin"] is not None else ""
                top.append(f"{r['product_name']} ({r['sku']}) at ${float(r.get('base_price') or 0):,.0f}{margin_note}")
            lead_fact = f"\n\nClosest catalog match: {hits[0]['content']}" if hits else ""
            return f"Here are the top matching items in our catalog under your {role} view: {'; '.join(top)}.{lead_fact}"

        if qid == "promotions_overview":
            promos = "; ".join(f"{r['promo_code']} ({r['campaign_name']}, {r['discount_pct']}% off)" for r in rows[:4])
            return f"We have {len(rows)} promotional campaigns on record, including {promos}."

        if qid == "inventory_levels":
            low_rows = [r for r in rows if int(r.get("stock_on_hand") or 0) <= int(r.get("reorder_point") or 0)]
            if low_rows:
                sample = "; ".join(
                    f"{r['sku']} at {r['warehouse_code']} ({r['stock_on_hand']} on hand vs reorder {r['reorder_point']})"
                    for r in low_rows[:3]
                )
                return f"Found {len(low_rows)} low-stock SKU alerts in this view: {sample}."
            return f"Here are the {len(rows)} warehouse inventory records from our global hubs ({rows[0].get('warehouse_code', 'US-EAST')} and others)."

        if qid == "product_reviews_summary":
            avg = sum(float(r.get("rating") or 0) for r in rows) / max(len(rows), 1)
            return (
                f'Recent verified customer reviews average {avg:.2f}/5 stars. '
                f'Highlight: "{rows[0].get("review_title")}" for {rows[0].get("product_name")} ({rows[0].get("rating")}/5).'
            )

        if qid == "monthly_product_sales":
            best = rows[0]
            return (
                f"Top product performance in the latest period is {best['product_name']} ({best['sku']}) "
                f"with {best['units_sold']} units sold generating ${float(best.get('total_revenue') or 0):,.2f}."
            )

        if qid == "customer_pii":
            return f"Showing {len(rows)} customer records permitted for role {role}. Let me know if you want to filter by VIP segment or country."

        if qid == "payment_transactions":
            return (
                f"Retrieved the latest {len(rows)} payment settlement records "
                f"(latest status: {rows[0].get('payment_status', 'settled')} via {rows[0].get('payment_method', 'card')})."
            )

        if qid == "audit_logs_view":
            denied = sum(1 for r in rows if r.get("decision") == "DENY")
            return f"Loaded the {len(rows)} most recent RBAC audit events ({denied} denied, {len(rows) - denied} allowed)."

        return f"Here are the {len(rows)} matching records for {table_data['title']}."

    if hits:
        primary = hits[0]["content"]
        secondary = f"\n\nAlso relevant: {hits[1]['content']}" if len(hits) > 1 else ""
        return f"{primary}{secondary}"

    return (
        f'I didn\'t find a specific match for "{question}" in your {role} e-commerce or CRM records. '
        f"Right now our B2B CRM tracks {crm_open_deals['cnt']} open deals (${float(crm_open_deals['val']):,.0f}), "
        "and you can ask me things like:\n"
        '• "Show monthly revenue trend"\n'
        '• "Tell me about BaristaPro Espresso Machine"\n'
        '• "Which promotions are active?"\n'
        '• "Show open CRM deals or leads"'
    )
