"""SQL templates, projected SQL builder, CRM context queries, and deterministic fallback synthesis."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..crm.repositories import mask_email, mask_text_pii
from ..db.client import get_connection, rows_to_dicts
from ..domain import get_domain_config, resolve_domain_config_path
from ..policy.pdp import evaluate_crm_access

SQL_TEMPLATES: dict[str, dict[str, Any]] = {}
_ROUTER_PATTERNS: list[tuple[str, re.Pattern[str]]] = []
_SYNCED_DOMAIN_PATH: Path | None = None


def _sync_query_context_from_config(*, force: bool = False) -> None:
    global _SYNCED_DOMAIN_PATH
    current_path = resolve_domain_config_path()
    if not force and _SYNCED_DOMAIN_PATH == current_path and SQL_TEMPLATES:
        return

    cfg = get_domain_config()
    SQL_TEMPLATES.clear()
    router_items: list[tuple[int, str, str, re.Pattern[str]]] = []

    for qid, tmpl in cfg.sql_templates.items():
        SQL_TEMPLATES[qid] = {
            "from_clause": tmpl.from_clause,
            "where_clause": tmpl.where_clause,
            "order_by": tmpl.order_by,
            "default_limit": tmpl.default_limit,
            "column_expressions": dict(tmpl.column_expressions),
            "role_expression_overrides": {r: dict(ov) for r, ov in tmpl.role_expression_overrides.items()},
        }
        if tmpl.routing_pattern:
            pat = re.compile(tmpl.routing_pattern, re.I)
            router_items.append((tmpl.routing_priority, qid, qid, pat))
        else:
            kw_terms = list(dict.fromkeys([*tmpl.routing_keywords, *cfg.synonyms.get(qid, ())]))
            if kw_terms:
                pat = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in kw_terms) + r")\b", re.I)
                router_items.append((tmpl.routing_priority, qid, qid, pat))

    router_items.sort(key=lambda item: (item[0], item[1]))
    _ROUTER_PATTERNS.clear()
    _ROUTER_PATTERNS.extend((qid, pat) for _, _, qid, pat in router_items)
    _SYNCED_DOMAIN_PATH = current_path


_sync_query_context_from_config(force=True)


def build_projected_sql(
    projected_columns: list[str],
    query_id: str,
    limit: int | None = None,
    *,
    role: str | None = None,
) -> tuple[str, list[str]]:
    """Build projected SELECT SQL solely from the column aliases authorized by the PDP."""
    _sync_query_context_from_config()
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
    _sync_query_context_from_config()
    for query_id, pattern in _ROUTER_PATTERNS:
        if pattern.search(q_lower):
            return query_id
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
