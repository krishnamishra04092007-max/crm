"""SQL templates, projected SQL builder, CRM context queries, and deterministic fallback synthesis."""
from __future__ import annotations

import re
from typing import Any

from ..crm.repositories import mask_email, mask_text_pii
from ..db.client import get_connection, rows_to_dicts
from ..policy.pdp import evaluate_crm_access

SQL_TEMPLATES: dict[str, dict[str, Any]] = {
    "public_catalog": {
        "from_clause": "ecom_products p JOIN ecom_categories c ON c.category_id = p.category_id",
        "where_clause": "",
        "order_by": "p.base_price DESC",
        "default_limit": 36,
        "column_expressions": {
            "product_id": "p.product_id",
            "sku": "p.sku",
            "product_name": "p.name",
            "category": "c.name",
            "brand": "p.brand",
            "price_tier": "p.price_tier",
            "base_price": "p.base_price",
            "unit_cost": "p.unit_cost",
            "base_margin": "ROUND(p.base_price - p.unit_cost, 2)",
            "is_active": "p.is_active",
        },
    },
    "promotions_overview": {
        "from_clause": "ecom_promotions pr",
        "where_clause": "",
        "order_by": "pr.starts_at ASC",
        "default_limit": 20,
        "column_expressions": {
            "promo_code": "pr.promo_code",
            "campaign_name": "pr.campaign_name",
            "discount_pct": "pr.discount_pct",
            "starts_at": "pr.starts_at",
            "ends_at": "pr.ends_at",
        },
    },
    "product_reviews_summary": {
        "from_clause": (
            "ecom_product_reviews r JOIN ecom_products p ON p.product_id = r.product_id "
            "JOIN ecom_customers c ON c.customer_id = r.customer_id"
        ),
        "where_clause": "",
        "order_by": "r.reviewed_at DESC",
        "default_limit": 25,
        "column_expressions": {
            "review_id": "r.review_id",
            "sku": "p.sku",
            "product_name": "p.name",
            "customer_segment": "c.segment",
            "customer_name": "c.full_name",
            "rating": "r.rating",
            "review_title": "r.review_title",
            "reviewed_date": "substr(r.reviewed_at, 1, 10)",
            "reviewed_at": "r.reviewed_at",
        },
    },
    "monthly_revenue_trend": {
        "from_clause": "v_monthly_revenue_trend m",
        "where_clause": "",
        "order_by": "m.sales_month ASC",
        "default_limit": 12,
        "column_expressions": {
            "sales_month": "m.sales_month",
            "total_orders": "m.total_orders",
            "unique_customers": "m.unique_customers",
            "net_merchandise_sales": "m.net_merchandise_sales",
            "gross_billed_amount": "m.gross_billed_amount",
            "avg_order_value": "m.avg_order_value",
            "prev_month_sales": "m.prev_month_sales",
            "mom_growth_pct": "m.mom_growth_pct",
        },
    },
    "monthly_product_sales": {
        "from_clause": "v_monthly_product_sales mp",
        "where_clause": "",
        "order_by": "mp.sales_month DESC, mp.total_revenue DESC",
        "default_limit": 30,
        "column_expressions": {
            "sales_month": "mp.sales_month",
            "category_name": "mp.category_name",
            "sku": "mp.sku",
            "product_name": "mp.product_name",
            "price_tier": "mp.price_tier",
            "order_count": "mp.order_count",
            "units_sold": "mp.units_sold",
            "min_selling_price": "mp.min_selling_price",
            "avg_selling_price": "mp.avg_selling_price",
            "max_selling_price": "mp.max_selling_price",
            "total_revenue": "mp.total_revenue",
            "total_gross_profit": "mp.total_gross_profit",
        },
    },
    "sales_summary": {
        "from_clause": "v_sales_summary vs",
        "where_clause": "",
        "order_by": "vs.order_date DESC",
        "default_limit": 25,
        "column_expressions": {
            "order_id": "vs.order_id",
            "order_number": "vs.order_number",
            "order_date": "vs.order_date",
            "sales_month": "vs.sales_month",
            "sales_channel": "vs.sales_channel",
            "customer_id": "vs.customer_id",
            "customer_segment": "vs.customer_segment",
            "customer_country": "vs.customer_country",
            "warehouse_code": "vs.warehouse_code",
            "promo_code": "vs.promo_code",
            "sku": "vs.sku",
            "product_name": "vs.product_name",
            "quantity": "vs.quantity",
            "unit_price_at_sale": "vs.unit_price_at_sale",
            "unit_cost_at_sale": "vs.unit_cost_at_sale",
            "net_item_revenue": "vs.net_item_revenue",
            "gross_profit": "vs.gross_profit",
        },
    },
    "price_history": {
        "from_clause": "ecom_price_history ph JOIN ecom_products p ON p.product_id = ph.product_id",
        "where_clause": "",
        "order_by": "ph.effective_from DESC, p.sku ASC",
        "default_limit": 40,
        "column_expressions": {
            "sku": "p.sku",
            "product_name": "p.name",
            "unit_price": "ph.unit_price",
            "effective_from": "ph.effective_from",
            "effective_to": "ph.effective_to",
            "reason": "ph.reason",
        },
    },
    "inventory_levels": {
        "from_clause": (
            "ecom_inventory i JOIN ecom_warehouses w ON w.warehouse_id = i.warehouse_id "
            "JOIN ecom_products p ON p.product_id = i.product_id"
        ),
        "where_clause": "",
        "order_by": "i.stock_on_hand ASC",
        "default_limit": 36,
        "column_expressions": {
            "warehouse_code": "w.code",
            "region": "w.region",
            "sku": "p.sku",
            "product_name": "p.name",
            "stock_on_hand": "i.stock_on_hand",
            "reorder_point": "i.reorder_point",
        },
    },
    "orders_line_items": {
        "from_clause": (
            "ecom_order_items oi JOIN ecom_orders o ON o.order_id = oi.order_id "
            "JOIN ecom_products p ON p.product_id = oi.product_id"
        ),
        "where_clause": "",
        "order_by": "o.order_date DESC, oi.order_item_id DESC",
        "default_limit": 30,
        "column_expressions": {
            "order_id": "o.order_id",
            "order_number": "o.order_number",
            "customer_id": "o.customer_id",
            "order_status": "o.order_status",
            "sales_channel": "o.sales_channel",
            "order_date": "o.order_date",
            "sku": "p.sku",
            "quantity": "oi.quantity",
            "unit_price_at_sale": "oi.unit_price_at_sale",
            "unit_cost_at_sale": "oi.unit_cost_at_sale",
            "item_discount": "oi.item_discount",
            "line_total": "oi.line_total",
        },
        "role_expression_overrides": {
            "analyst": {
                "order_date": "substr(o.order_date, 1, 10)",
            },
        },
    },
    "customer_pii": {
        "from_clause": "ecom_customers c",
        "where_clause": "",
        "order_by": "c.customer_id ASC",
        "default_limit": 30,
        "column_expressions": {
            "customer_id": "c.customer_id",
            "full_name": "c.full_name",
            "email": "c.email",
            "segment": "c.segment",
            "city": "c.city",
            "country": "c.country",
            "signup_date": "c.signup_date",
        },
    },
    "payment_transactions": {
        "from_clause": "ecom_payments pay JOIN ecom_orders o ON o.order_id = pay.order_id",
        "where_clause": "",
        "order_by": "pay.payment_id DESC",
        "default_limit": 30,
        "column_expressions": {
            "payment_id": "pay.payment_id",
            "order_number": "o.order_number",
            "payment_method": "pay.payment_method",
            "payment_status": "pay.payment_status",
            "amount_paid": "pay.amount_paid",
            "paid_at": "pay.paid_at",
        },
    },
    "audit_logs_view": {
        "from_clause": "audit_logs a",
        "where_clause": "",
        "order_by": "a.event_ts DESC, a.audit_id DESC",
        "default_limit": 50,
        "column_expressions": {
            "audit_id": "a.audit_id",
            "event_ts": "a.event_ts",
            "actor_role": "a.actor_role",
            "action": "a.action",
            "resource": "a.resource",
            "decision": "a.decision",
            "reason": "a.reason",
            "result_count": "a.result_count",
        },
    },
}


def build_projected_sql(
    projected_columns: list[str],
    query_id: str,
    limit: int | None = None,
    *,
    role: str | None = None,
) -> tuple[str, list[str]]:
    """Build projected SELECT SQL solely from the column aliases authorized by the PDP."""
    tmpl = SQL_TEMPLATES[query_id]
    col_map = tmpl["column_expressions"]
    overrides = tmpl.get("role_expression_overrides", {}).get(role or "", {})
    if not projected_columns:
        raise ValueError(f"PDP returned no projected columns for '{query_id}'.")
    select_parts: list[str] = []
    columns: list[str] = []
    for alias in projected_columns:
        if alias not in col_map:
            raise ValueError(f"Unknown projected column '{alias}' for SQL template '{query_id}'.")
        expr = overrides.get(alias, col_map[alias])
        select_parts.append(f"{expr} AS {alias}")
        columns.append(alias)
    row_limit = max(1, min(int(limit), 200)) if limit else tmpl["default_limit"]
    where_sql = f" WHERE {tmpl['where_clause']}" if tmpl["where_clause"] else ""
    sql = f"SELECT {', '.join(select_parts)} FROM {tmpl['from_clause']}{where_sql} ORDER BY {tmpl['order_by']} LIMIT {row_limit}"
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


def _usd(val: float) -> str:
    return f"${val:,.0f}" if val == int(val) else f"${val:,.2f}"


def query_crm_context_for_question(role: str, q_lower: str) -> tuple[dict[str, Any] | None, str]:
    conn = get_connection()
    try:
        if re.search(r"\b(lead|leads|convert|inbound|prospect)\b", q_lower):
            if not evaluate_crm_access(role, "leads", "read").allowed:
                return None, ""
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
                    "name": mask_text_pii(l["name"] or l["title"], role),
                    "company": mask_text_pii(l["company"] or "—", role),
                    "status": l["status"],
                    "estimated_value": l["estimated_value"],
                    "email": mask_email(l["email"], role) or "—",
                }
                for l in raw_leads
            ]
            open_cnt = sum(1 for l in raw_leads if l["status"] != "Converted")
            total_est = sum(float(l["estimated_value"] or 0) for l in raw_leads)
            top_name = mask_text_pii((raw_leads[0]["name"] or raw_leads[0]["title"]) if raw_leads else "N/A", role)
            top_comp = mask_text_pii((raw_leads[0]["company"] or "Independent") if raw_leads else "N/A", role)
            top_val = float(raw_leads[0]["estimated_value"] or 0) if raw_leads else 0.0
            summary = mask_text_pii(
                f"There are {len(raw_leads)} B2B leads ({open_cnt} active/unconverted) worth {_usd(total_est)} "
                f"in estimated pipeline value. Top lead: {top_name} ({top_comp}) at {_usd(top_val)}.",
                role,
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
            if not evaluate_crm_access(role, "deals", "read").allowed:
                return None, ""
            if re.search(r"\b(quote|quotes)\b", q_lower) and not re.search(
                r"\b(deal|deals|pipeline|rotting|kanban|won|stage)\b", q_lower
            ):
                if not evaluate_crm_access(role, "quotes", "read").allowed:
                    return None, ""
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
            summary = mask_text_pii(
                f"Currently we have {len(open_deals)} open wholesale/B2B deals totaling {_usd(total_open_val)}"
                f"{rotting_note}. Largest open deal: {top_deal_str}.",
                role,
            )
            return (
                {
                    "query_id": "crm_deals",
                    "title": "B2B CRM Deals Pipeline",
                    "columns": ["title", "account_name", "stage", "value"],
                    "rows": [
                        {
                            "title": mask_text_pii(d["title"], role),
                            "account_name": mask_text_pii(d["account_name"], role),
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
