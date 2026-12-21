"""Query pipeline orchestration for Copilot RAG and projected SQL."""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from ..audit.logger import log_audit_event
from ..db.client import get_connection, rows_to_dicts
from ..domain import get_domain_config
from ..llm.chat_client import CHAT_MODEL, ask_gemma_llm
from ..llm.embedder import EMBED_MODEL
from ..policy.pdp import evaluate_crm_access, evaluate_rag_access, evaluate_sql_access
from ..policy.pep.output import enforce_output_policy
from ..vectorstore.sqlite_store import vector_search
from .context import (
    build_projected_sql_with_params,
    compute_table_facts,
    detect_category_intent,
    match_sql_template_for_question,
    parse_month_window,
    query_crm_context_for_question,
    suggest_closest_categories,
    synthesize_natural_answer,
)
from .intent import build_conversational_reply, detect_chat_intent


async def enforce_rag_ask(
    *,
    role: str,
    question: str,
    doc_type: str | None = None,
    top_k: int = 3,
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
        return enforce_output_policy(
            decision.role,
            {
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
            },
            operator_id=operator_id,
            action="rag_ask",
        )

    allowed_docs = list(decision.allowed_doc_types)
    intent = detect_chat_intent(question)

    # Conversational chat: call configured Ollama chat model in conversational mode (no forced SQL/RAG dumps!)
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
        return enforce_output_policy(
            decision.role,
            {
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
            },
            operator_id=operator_id,
            action="rag_ask",
        )

    # 1. Semantic Vector Retrieval using `nomic-embed-text:latest` scoped strictly to RBAC doc_types
    hits, embed_backend = await vector_search(
        question,
        top_k=max(1, min(int(top_k or 3), 5)),
        doc_type=doc_type,
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=list(decision.allowed_schema_relations),
    )

    # 2. Selective SQL Template or Live CRM Pipeline Context
    q_lower = question.lower()
    crm_table, crm_summary = query_crm_context_for_question(decision.role, q_lower)
    requested_months, exclude_partial = parse_month_window(q_lower)
    cat_status, cat_value, available_categories = (
        ("none", None, []) if crm_table else detect_category_intent(question)
    )

    if cat_status in ("unknown", "ambiguous"):
        if cat_status == "ambiguous":
            clarification = (
                f"Your question matches multiple categories: {', '.join(available_categories)}. "
                "Which category would you like to see?"
            )
            clarify_reason = f"Ambiguous category clarification under role '{decision.role}'."
        else:
            suggestions = suggest_closest_categories(cat_value or "", available_categories, max_suggestions=2)
            suggestion_note = (
                f" Closest match{'es' if len(suggestions) > 1 else ''}: {', '.join(suggestions)}."
                if suggestions
                else ""
            )
            clarification = (
                f'I don\'t have a category called "{cat_value}". '
                f"Available categories are: {', '.join(available_categories)}.{suggestion_note} "
                "Which category would you like to see?"
            )
            clarify_reason = f"Unknown category clarification under role '{decision.role}'."
        audit_id = log_audit_event(
            role=decision.role,
            action="rag_ask",
            resource=decision.resource,
            decision="ALLOW",
            reason=clarify_reason,
            request_detail=detail,
            result_count=0,
        )
        return enforce_output_policy(
            decision.role,
            {
                "allowed": True,
                "decision": "ALLOW",
                "audit_id": audit_id,
                "role": decision.role,
                "resource": decision.resource,
                "reason": decision.reason,
                "answer": clarification,
                "steps": [
                    {"label": f"RBAC Policy Check ({decision.role})", "status": "complete", "detail": f"Scope: {', '.join(allowed_docs)}"}
                ],
                "table": None,
                "hits": hits,
                "allowed_doc_types": allowed_docs,
                "models": {"embed": embed_backend, "llm": CHAT_MODEL},
            },
            operator_id=operator_id,
            action="rag_ask",
        )

    filter_values: dict[str, Any] | None = None
    matched_qid = None if crm_table else match_sql_template_for_question(q_lower)
    if crm_table:
        auto_query_id = None
    elif (
        cat_status == "match"
        and cat_value
        and matched_qid in (None, "category_sales_summary", "monthly_revenue_trend", "monthly_product_sales", "public_catalog")
        and (
            matched_qid in (None, "category_sales_summary", "monthly_revenue_trend")
            or bool(re.search(r"\b(sales|revenue|sold|units|trend|month|months|performance|how much|how many)\b", q_lower))
        )
    ):
        auto_query_id = "category_sales_summary"
        filter_values = {"category_name": cat_value}
    else:
        auto_query_id = matched_qid

    table_data = crm_table
    conn = get_connection()
    try:
        if not table_data and auto_query_id:
            sql_decision = evaluate_sql_access(decision.role, auto_query_id)
            if sql_decision.allowed:
                fetch_months = (requested_months + 1) if (requested_months and exclude_partial) else requested_months
                sql, columns, sql_params = build_projected_sql_with_params(
                    sql_decision.projected_columns,
                    auto_query_id,
                    limit=None,
                    role=sql_decision.role,
                    filter_values=filter_values,
                    months_limit=fetch_months,
                )
                rows = rows_to_dicts(conn.execute(sql, sql_params).fetchall())
                if requested_months and exclude_partial and rows:
                    tmpl_cfg = get_domain_config().sql_templates.get(auto_query_id)
                    time_col = (tmpl_cfg.time_column if tmpl_cfg else "") or (
                        "sales_month" if "sales_month" in columns else ""
                    )
                    if time_col and time_col in columns:
                        current_ym = date.today().strftime("%Y-%m")
                        distinct_months = sorted({str(r[time_col]) for r in rows if r.get(time_col)})
                        complete_months = [m for m in distinct_months if m[:7] != current_ym]
                        keep_months = set(complete_months[-requested_months:]) if complete_months else set(distinct_months[-requested_months:])
                        rows = [r for r in rows if str(r.get(time_col) or "") in keep_months]
                table_data = {
                    "query_id": auto_query_id,
                    "title": auto_query_id.replace("_", " ").title(),
                    "columns": columns,
                    "rows": rows,
                }

        crm_open_deals = {"cnt": 0, "val": 0.0}
        deals_authorized = evaluate_crm_access(decision.role, "deals", "read").allowed
        if deals_authorized:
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

    # 3. Grounded Context Synthesis via configured Ollama chat model
    ctx_parts = []
    if crm_summary:
        ctx_parts.append(f"CRM Data: {crm_summary}")
    if table_data and table_data.get("rows"):
        computed_facts = compute_table_facts(table_data)
        if computed_facts:
            ctx_parts.append(computed_facts)
        ctx_parts.append(f"SQL Table ({table_data['query_id']}): {json.dumps(table_data['rows'][:12])}")
    if hits:
        ctx_parts.append(
            "Retrieved Vector Chunks (cosine similarity):\n"
            + "\n".join(
                f"- [{h['doc_type']} | {h['doc_key']} | sim={h.get('similarity', h.get('score', 0))}] {h['content'][:400]}"
                for h in hits
            )
        )
    if deals_authorized:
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

    return enforce_output_policy(
        decision.role,
        {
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
        },
        operator_id=operator_id,
        action="rag_ask",
    )
