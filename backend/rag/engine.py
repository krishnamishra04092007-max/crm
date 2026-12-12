from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from ..db.client import get_connection, rows_to_dicts
from ..security.pdp import build_projected_sql, evaluate_rag_access, evaluate_sql_access
from ..security.pep import log_audit_event
from .vector_store import EMBED_MODEL, OLLAMA_URL, is_local_ollama_url, vector_search

CHAT_MODEL = os.getenv("CHAT_MODEL", "gemma4:12b")


def detect_chat_intent(question: str) -> str:
    q = question.strip().lower()

    if re.match(
        r"^(hi+|hii+|hello+|hey+|heyy+|yo|sup|hola|namaste|good\s+(morning|afternoon|evening|night)"
        r"|hi there|hello there|hey there|howdy|how\s+are\s+you(\s+doing)?|how'?s\s+it\s+going|what'?s\s+up|wassup)([!.,?\s]*)$",
        q,
    ) or re.match(r"^(hi|hello|hey)[,!\s]+(copilot|assistant|ai|bot|there)[!.,?\s]*$", q):
        return "greeting"

    if re.match(r"^(thanks?(\s+a\s+lot|\s+very\s+much)?|thank\s+you(\s+so\s+much)?|thx|ty|appreciate\s+it)[!.,?\s]*$", q):
        return "thanks"

    if re.match(r"^(bye|goodbye|see\s+ya|see\s+you(\s+later)?|cya|take\s+care|good\s*night)[!.,?\s]*$", q):
        return "farewell"

    if re.match(r"^(ok|okay|k|cool|nice|great|awesome|got\s+it|sounds\s+good|makes\s+sense|sure)[!.,?\s]*$", q):
        return "ack"

    if re.match(
        r"^(help|what\s+can\s+you\s+do|who\s+are\s+you|who\s+am\s+i|what('?s|\s+is)\s+my\s+role"
        r"|my\s+role|my\s+permissions|what\s+access\s+do\s+i\s+have|what\s+can\s+i\s+ask)[?!.,\s]*$",
        q,
    ) or re.search(r"\b(what can you do|your capabilities|what access do i have|my permissions|which tables can i)\b", q):
        return "help"

    return "domain"


def build_conversational_reply(intent: str, role: str, question: str) -> str:
    q = question.lower()
    capabilities_by_role = {
        "intern": (
            "You're signed in as Intern, so I can help you explore the public product catalog, "
            "promotional campaigns, verified product ratings, monthly revenue trends, and masked CRM deals/leads."
        ),
        "analyst": (
            "You're signed in as Analyst, so I can answer questions on sales analytics, unit costs and gross margins, "
            "price history, multi-warehouse inventory levels, order trends, promotions, and CRM deals/leads."
        ),
        "manager": (
            "You're signed in as Manager with full access across all e-commerce tables, revenue & margin analytics, "
            "customer PII, payment settlements, warehouse stock, CRM pipelines, and RBAC audit logs."
        ),
    }

    if intent == "greeting":
        if re.search(r"how\s+are\s+you|how'?s\s+it\s+going|what'?s\s+up|wassup", q):
            return f"Doing great, thanks for asking! {capabilities_by_role[role]}\n\nWhat would you like to check today?"
        return (
            f"Hi! I'm Commerce & CRM AI. {capabilities_by_role[role]}\n\n"
            "Ask me anything about our products, revenue trends, promotions, or CRM pipeline—or click one of the prompts below."
        )

    if intent == "thanks":
        return "You're welcome! Let me know if there's anything else you'd like to look up."

    if intent == "farewell":
        return "Goodbye! Feel free to reach out whenever you need e-commerce metrics or CRM pipeline insights."

    if intent == "ack":
        return "Sounds good! Let me know whenever you want to dig into another product, metric, or CRM deal."

    if role == "intern":
        examples = [
            "What's our monthly revenue trend?",
            "Show top products in Home & Kitchen",
            "Which promotions are running?",
            "How is the CRM deals pipeline looking?",
        ]
    elif role == "analyst":
        examples = [
            "Which warehouses have low stock alerts?",
            "Show products with the highest gross margin",
            "Summarize recent price revisions",
            "Which CRM deals are open or rotting?",
        ]
    else:
        examples = [
            "Show monthly revenue trend and MoM growth",
            "List recent payment settlements",
            "Look up top VIP customer accounts",
            "Show recent RBAC denied audit events",
        ]

    joined = "\n• ".join(examples)
    return f"{capabilities_by_role[role]}\n\nYou can ask naturally, for example:\n• {joined}"


async def ask_gemma_llm(
    *,
    role: str,
    question: str,
    history: list[dict[str, str]],
    context_summary: str | None = None,
    conversational_only: bool = False,
) -> tuple[str | None, str]:
    """Query Ollama `gemma4:12b` cleanly bypassing localhost proxies."""
    trust_env = not is_local_ollama_url(OLLAMA_URL)

    if conversational_only:
        system_content = (
            f'You are Commerce & CRM AI powered by gemma4:12b inside a company CRM + E-Commerce workspace. '
            f'The user has active RBAC role "{role}". Reply naturally, warmly, and concisely in 1-3 short sentences '
            "like a helpful teammate. Do NOT dump tables, SKUs, or statistics unless the user asks for them."
        )
    else:
        system_content = (
            f'You are Commerce & CRM AI inside an enterprise e-commerce + CRM app. The active user has RBAC role "{role}". '
            "Answer clearly, concisely, and naturally using ONLY the retrieved RBAC-authorized context and SQL rows below. "
            "Cite concrete SKUs, figures, or deal names when directly relevant, and never invent or leak restricted fields "
            "outside the caller's role.\n\n"
            f"Authorized Context:\n{context_summary or 'No additional database records matched.'}"
        )

    messages = [
        {"role": "system", "content": system_content},
        *[{"role": h.get("sender", "user"), "content": h.get("text", "")} for h in history[-6:]],
        {"role": "user", "content": question},
    ]

    try:
        async with httpx.AsyncClient(trust_env=trust_env, timeout=90.0) as client:
            res = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": CHAT_MODEL,
                    "stream": False,
                    "think": False,
                    "keep_alive": "15m",
                    "options": {"num_predict": 320, "temperature": 0.25},
                    "messages": messages,
                },
            )
            if res.status_code != 200:
                return None, "fallback"
            content = (res.json().get("message") or {}).get("content", "").strip()
            if content:
                return content, CHAT_MODEL
            return None, "fallback"
    except Exception:
        return None, "fallback"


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


async def enforce_rag_ask(
    *,
    role: str,
    question: str,
    doc_type: str | None = None,
    top_k: int = 5,
    operator_id: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    decision = evaluate_rag_access(role, question, doc_type)
    detail = f"[{operator_id}] {question}" if operator_id else question

    if not decision.allowed:
        audit_id = log_audit_event(
            role=decision.role,
            action="rag_ask",
            resource=decision.resource,
            decision="DENY",
            reason=decision.reason,
            request_detail=detail,
            result_count=0,
        )
        return {
            "allowed": False,
            "decision": "DENY",
            "audit_id": audit_id,
            "role": decision.role,
            "resource": decision.resource,
            "reason": decision.reason,
            "answer": f"ACCESS DENIED [{decision.role.upper()}]: {decision.reason}",
            "steps": [{"label": f"RBAC PDP Check ({decision.role})", "status": "denied", "detail": decision.reason}],
            "table": None,
            "hits": [],
            "allowed_doc_types": [],
            "models": {"embed": EMBED_MODEL, "llm": CHAT_MODEL},
        }

    allowed_docs = list(decision.allowed_doc_types)
    intent = detect_chat_intent(question)

    # Conversational chat: call gemma4:12b in conversational mode (no forced SQL/RAG dumps!)
    if intent != "domain":
        if intent == "help":
            reply = build_conversational_reply(intent, decision.role, question)
            llm_used = CHAT_MODEL
        else:
            llm_reply, llm_used = await ask_gemma_llm(
                role=decision.role,
                question=question,
                history=history or [],
                conversational_only=True,
            )
            reply = llm_reply or build_conversational_reply(intent, decision.role, question)

        audit_id = log_audit_event(
            role=decision.role,
            action="rag_ask",
            resource=f"chat:{intent}",
            decision="ALLOW",
            reason=f"Conversational '{intent}' via {llm_used} under role '{decision.role}'.",
            request_detail=detail,
            result_count=0,
        )
        return {
            "allowed": True,
            "decision": "ALLOW",
            "audit_id": audit_id,
            "role": decision.role,
            "resource": decision.resource,
            "reason": decision.reason,
            "answer": reply,
            "steps": [],
            "table": None,
            "hits": [],
            "allowed_doc_types": allowed_docs,
            "models": {"embed": EMBED_MODEL, "llm": llm_used},
        }

    # 1. Semantic Vector Retrieval using `nomic-embed-text:latest` scoped strictly to RBAC doc_types
    hits, embed_backend = await vector_search(
        question,
        top_k=max(1, min(int(top_k or 5), 8)),
        doc_type=doc_type,
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=list(decision.allowed_schema_relations),
    )

    # 2. Selective SQL Template or Live CRM Pipeline Context
    q_lower = question.lower()
    crm_table, crm_summary = query_crm_context_for_question(decision.role, q_lower)
    auto_query_id = None if crm_table else match_sql_template_for_question(q_lower)

    table_data = crm_table
    conn = get_connection()
    try:
        if not table_data and auto_query_id:
            sql_decision = evaluate_sql_access(decision.role, auto_query_id)
            if sql_decision.allowed:
                sql, columns = build_projected_sql(decision.role, auto_query_id, 6)
                rows = rows_to_dicts(conn.execute(sql).fetchall())
                table_data = {
                    "query_id": auto_query_id,
                    "title": auto_query_id.replace("_", " ").title(),
                    "columns": columns,
                    "rows": rows,
                }

        crm_open_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt, ROUND(COALESCE(SUM(d.value), 0), 2) AS val
            FROM deals d JOIN pipeline_stages ps ON ps.id = d.stage_id
            WHERE ps.is_won = 0 AND ps.is_lost = 0
            """
        ).fetchone()
        crm_open_deals = dict(crm_open_row) if crm_open_row else {"cnt": 0, "val": 0.0}
    finally:
        conn.close()

    # 3. Grounded Context Synthesis via `gemma4:12b`
    ctx_parts = []
    if crm_summary:
        ctx_parts.append(f"CRM Data: {crm_summary}")
    if table_data and table_data.get("rows"):
        ctx_parts.append(f"SQL Table ({table_data['query_id']}): {json.dumps(table_data['rows'][:6])}")
    if hits:
        ctx_parts.append(
            "Retrieved Vector Chunks (cosine similarity):\n"
            + "\n".join(
                f"- [{h['doc_type']} | {h['doc_key']} | sim={h.get('similarity', h.get('score', 0))}] {h['content']}"
                for h in hits
            )
        )
    ctx_parts.append(
        f"CRM Open Pipeline Summary: {crm_open_deals['cnt']} open deals totaling ${float(crm_open_deals['val']):,.0f}."
    )

    llm_answer, llm_used = await ask_gemma_llm(
        role=decision.role,
        question=question,
        history=history or [],
        context_summary="\n\n".join(ctx_parts),
        conversational_only=False,
    )

    final_answer = llm_answer or synthesize_natural_answer(
        role=decision.role,
        question=question,
        table_data=table_data,
        hits=hits,
        crm_summary=crm_summary,
        crm_open_deals=crm_open_deals,
    )

    audit_id = log_audit_event(
        role=decision.role,
        action="rag_ask",
        resource=decision.resource,
        decision="ALLOW",
        reason=f"{decision.reason} [embed={embed_backend}; llm={llm_used}]",
        request_detail=detail,
        result_count=len(hits) + (len(table_data["rows"]) if table_data else 0),
    )

    steps = []
    if hits or table_data:
        steps.append(
            {"label": f"RBAC Policy Check ({decision.role})", "status": "complete", "detail": f"Scope: {', '.join(allowed_docs)}"}
        )
    if hits:
        matched_keys = ", ".join(f"{h['doc_key']} ({h.get('similarity', h.get('score', 0)):.2f})" for h in hits[:3])
        steps.append(
            {"label": f"Vector Search · {embed_backend} ({len(hits)} chunks)", "status": "complete", "detail": matched_keys}
        )
    if table_data:
        steps.append(
            {"label": f"load_{table_data['query_id']}", "status": "complete", "detail": f"{len(table_data['columns'])} projected columns"}
        )
    if hits or table_data:
        steps.append(
            {"label": f"LLM Answer · {llm_used}", "status": "complete", "detail": f"Grounded synthesis with {CHAT_MODEL}"}
        )

    return {
        "allowed": True,
        "decision": "ALLOW",
        "audit_id": audit_id,
        "role": decision.role,
        "resource": decision.resource,
        "reason": decision.reason,
        "answer": final_answer,
        "steps": steps,
        "table": table_data,
        "hits": hits,
        "allowed_doc_types": allowed_docs,
        "models": {"embed": embed_backend, "llm": llm_used},
    }
