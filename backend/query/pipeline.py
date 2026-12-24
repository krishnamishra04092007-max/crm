"""Query pipeline orchestration for Copilot RAG and projected SQL."""
from __future__ import annotations

import copy
import json
import re
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

from ..audit.logger import log_audit_event
from ..db.client import get_connection, rows_to_dicts
from ..domain import get_domain_config, get_domain_config_hash
from ..llm.chat_client import CHAT_MODEL, ask_gemma_llm
from ..llm.embedder import EMBED_MODEL
from ..policy.pdp import evaluate_crm_access, evaluate_rag_access, evaluate_sql_access
from ..policy.pdp.rag_rules import is_hit_visible_to_caller
from ..policy.pep.output import enforce_output_policy
from ..vectorstore.sqlite_store import get_rag_index_version, vector_search
from .blocks import attach_blocks_to_payload
from .cache import (
    ANSWER_CACHE,
    is_cache_enabled,
    is_date_dependent_question,
    normalize_question,
)
from .context import (
    build_deterministic_lookup_answer,
    build_projected_sql_with_params,
    choose_chart_column,
    compute_table_facts,
    detect_category_intent,
    detect_forecast_intent,
    format_metric_value,
    is_fast_lookup_enabled,
    is_simple_sql_lookup,
    match_sql_template_for_question,
    parse_llm_prediction,
    parse_month_window,
    query_crm_context_for_question,
    resolve_forecast_metric,
    strip_prediction_line,
    synthesize_natural_answer,
)
from .forecast import advance_month_ym, forecast_next_months, is_newest_month_partial
from .grounding import apply_number_grounding, build_provenance
from .intent import build_conversational_reply, detect_chat_intent


def _table_includes_partial_month(table_data: dict[str, Any] | None) -> bool:
    if not table_data or not table_data.get("rows"):
        return False
    rows: list[dict[str, Any]] = table_data["rows"]
    columns: list[str] = list(table_data.get("columns") or [])
    qid = str(table_data.get("query_id") or "")
    tmpl = get_domain_config().sql_templates.get(qid)
    time_col = (tmpl.time_column if tmpl and tmpl.time_column in columns else None) or ("sales_month" if "sales_month" in columns else None)
    if not time_col:
        return False
    val_col = next(
        (c for c in columns if c != time_col and not c.endswith("_id") and any(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) for r in rows)),
        None,
    )
    by_m: dict[str, float] = {}
    for r in rows:
        m_val = str(r.get(time_col) or "")
        if m_val:
            by_m[m_val] = by_m.get(m_val, 0.0) + (float(r.get(val_col) or 0.0) if val_col else 0.0)
    if not by_m:
        return False
    return is_newest_month_partial([(m, by_m[m]) for m in sorted(by_m.keys())], today=date.today())


def _build_answer_cache_key(role: str, question: str, doc_type: str | None, top_k: int) -> tuple[str, str, str, int, str, str]:
    return (role, normalize_question(question), doc_type or "", max(1, min(int(top_k or 3), 5)), get_rag_index_version(), get_domain_config_hash())


def _payload_has_acl_hits(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    for h in payload.get("hits") or []:
        if not isinstance(h, dict):
            continue
        if str(h.get("doc_type") or "").strip() == "uploaded_pdf":
            return True
        meta = h.get("metadata") if isinstance(h.get("metadata"), dict) else {}
        acl_roles = h.get("acl_roles") if "acl_roles" in h else meta.get("acl_roles", "")
        owner = h.get("owner_operator_id") if "owner_operator_id" in h else meta.get("owner_operator_id", "")
        if str(acl_roles or "").strip() or str(owner or "").strip():
            return True
    return False


def _should_cache_answer(
    *, question: str, history: list[dict[str, str]] | None, is_forecast: bool, crm_table: dict[str, Any] | None,
    llm_used: str, table_data: dict[str, Any] | None, checked_payload: dict[str, Any], was_replaced: bool = False,
) -> bool:
    if not is_cache_enabled() or was_replaced or history or is_forecast or crm_table is not None:
        return False
    if is_date_dependent_question(question) or llm_used == "fallback":
        return False
    if not checked_payload.get("allowed") or checked_payload.get("decision") != "ALLOW":
        return False
    if _payload_has_acl_hits(checked_payload):
        return False
    return not _table_includes_partial_month(table_data)


def _extract_sources(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"doc_key": h.get("doc_key"), "doc_type": h.get("doc_type"), "similarity": h.get("similarity", h.get("score", 0))} for h in hits]


def _ndjson_line(payload: dict[str, Any]) -> str:
    return json.dumps(payload, default=str) + "\n"


def _check_meta_gate(
    role: str, *, table_data: dict[str, Any] | None, hits: list[dict[str, Any]],
    operator_id: str | None, forecast: dict[str, Any] | None = None,
    value_column: str | None = None, scope_label: str | None = None,
) -> tuple[dict[str, Any], bool]:
    meta_check = enforce_output_policy(
        role, {"allowed": True, "decision": "ALLOW", "answer": "", "table": table_data, "hits": hits},
        operator_id=operator_id, action="rag_ask",
    )
    if not meta_check.get("allowed") or meta_check.get("decision") != "ALLOW":
        attach_blocks_to_payload(meta_check)
        return meta_check, False
    attach_blocks_to_payload(meta_check, forecast=forecast, value_column=value_column, scope_label=scope_label)
    return meta_check, True


def _build_deny_response(
    *, role: str, resource: str, reason: str, audit_id: int | None,
    step_label: str, allowed_docs: list[str], embed_backend: str, operator_id: str | None,
) -> dict[str, Any]:
    checked = enforce_output_policy(
        role,
        {
            "allowed": False, "decision": "DENY", "audit_id": audit_id, "role": role,
            "resource": resource, "reason": reason,
            "answer": f"ACCESS DENIED [{role.upper()}]: {reason}",
            "steps": [{"label": step_label, "status": "denied", "detail": reason}],
            "table": None, "hits": [], "allowed_doc_types": allowed_docs,
            "models": {"embed": embed_backend, "llm": CHAT_MODEL},
        },
        operator_id=operator_id, action="rag_ask",
    )
    attach_blocks_to_payload(checked)
    return checked


def _finalize_allow_payload(
    *, role: str, audit_id: int | None, resource: str, reason: str, answer: str,
    steps: list[dict[str, Any]], table_data: dict[str, Any] | None, hits: list[dict[str, Any]],
    allowed_docs: list[str], embed_backend: str, llm_used: str, operator_id: str | None,
    provenance: dict[str, Any] | None = None, forecast: dict[str, Any] | None = None,
    value_column: str | None = None, scope_label: str | None = None,
) -> tuple[dict[str, Any], bool]:
    payload: dict[str, Any] = {
        "allowed": True, "decision": "ALLOW", "audit_id": audit_id, "role": role,
        "resource": resource, "reason": reason, "answer": answer, "steps": steps,
        "table": table_data, "hits": hits, "allowed_doc_types": allowed_docs,
        "models": {"embed": embed_backend, "llm": llm_used},
    }
    if provenance is not None:
        payload["provenance"] = provenance
    checked = enforce_output_policy(role, payload, operator_id=operator_id, action="rag_ask")
    return checked, attach_blocks_to_payload(
        checked, forecast=forecast, value_column=value_column, scope_label=scope_label
    )


def _filter_partial_month_rows(
    rows: list[dict[str, Any]],
    columns: list[str],
    auto_query_id: str,
    requested_months: int,
) -> list[dict[str, Any]]:
    tmpl_cfg = get_domain_config().sql_templates.get(auto_query_id)
    time_col = (tmpl_cfg.time_column if tmpl_cfg else "") or ("sales_month" if "sales_month" in columns else "")
    if not time_col or time_col not in columns:
        return rows
    distinct_months = sorted({str(r[time_col]) for r in rows if r.get(time_col)})
    val_col = next(
        (
            c
            for c in columns
            if c != time_col
            and not c.endswith("_id")
            and any(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) for r in rows)
        ),
        None,
    )
    if val_col:
        by_m: dict[str, float] = {}
        for r in rows:
            m_s = str(r.get(time_col) or "")
            if m_s:
                by_m[m_s] = by_m.get(m_s, 0.0) + float(r.get(val_col) or 0.0)
        month_series = [(m_s, by_m[m_s]) for m_s in distinct_months]
    else:
        month_series = [(m_s, 0.0) for m_s in distinct_months]
    is_partial = is_newest_month_partial(month_series, today=date.today())
    complete_months = distinct_months[:-1] if is_partial else distinct_months
    keep_months = set(complete_months[-requested_months:]) if complete_months else set(distinct_months[-requested_months:])
    return [r for r in rows if str(r.get(time_col) or "") in keep_months]


async def _run_pipeline(
    *,
    role: str,
    question: str,
    doc_type: str | None = None,
    top_k: int = 3,
    operator_id: str | None = None,
    history: list[dict[str, str]] | None = None,
    emit_meta: bool = False,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Single core pipeline yielding ('meta', meta_dict) and ('final', checked_payload)."""
    decision = evaluate_rag_access(role, question, doc_type)
    detail = f"[{operator_id}] {question}" if operator_id else question

    if not decision.allowed:
        audit_id = log_audit_event(
            role=decision.role, action="rag_ask", resource=decision.resource,
            decision="DENY", reason=decision.reason, request_detail=detail, result_count=0,
        )
        yield ("final", _build_deny_response(
            role=decision.role, resource=decision.resource, reason=decision.reason,
            audit_id=audit_id, step_label=f"RBAC PDP Check ({decision.role})",
            allowed_docs=[], embed_backend=EMBED_MODEL, operator_id=operator_id,
        ))
        return

    cache_eligible_input = is_cache_enabled() and not history and not is_date_dependent_question(question)
    cache_key = _build_answer_cache_key(decision.role, question, doc_type, top_k) if cache_eligible_input else None
    if cache_key is not None:
        cached = ANSWER_CACHE.get(cache_key)
        if cached is not None and _payload_has_acl_hits(cached):
            ANSWER_CACHE.delete(cache_key)
            cached = None
        if cached is not None:
            cached_payload = copy.deepcopy(cached)
            cached_table = cached_payload.get("table")
            cached_hits = cached_payload.get("hits") or []
            cached_payload["audit_id"] = log_audit_event(
                role=decision.role, action="rag_ask",
                resource=cached_payload.get("resource") or decision.resource,
                decision="ALLOW", reason=f"{cached_payload.get('reason', decision.reason)} [cache-hit]",
                request_detail=detail,
                result_count=len(cached_hits) + (len(cached_table["rows"]) if cached_table else 0),
            )
            checked = enforce_output_policy(decision.role, cached_payload, operator_id=operator_id, action="rag_ask")
            attach_blocks_to_payload(checked)
            if emit_meta and checked.get("allowed") and checked.get("decision") == "ALLOW":
                yield ("meta", {
                    "route": (cached_table or {}).get("query_id") or "rag",
                    "sources": _extract_sources(cached_hits),
                    "steps": checked.get("steps", []),
                    "table": cached_table,
                    "blocks": checked.get("blocks", []),
                    "allowed_doc_types": checked.get("allowed_doc_types", []),
                    "provenance": checked.get("provenance") or build_provenance(cached_table, cached_hits, "skipped"),
                })
            yield ("final", checked)
            return

    allowed_docs = list(decision.allowed_doc_types)
    intent = detect_chat_intent(question)

    if intent != "domain":
        if emit_meta:
            meta_check, meta_ok = _check_meta_gate(
                decision.role, table_data=None, hits=[], operator_id=operator_id
            )
            if not meta_ok:
                yield ("final", meta_check)
                return
            yield (
                "meta",
                {
                    "route": f"chat:{intent}",
                    "sources": [],
                    "steps": [],
                    "table": None,
                    "allowed_doc_types": allowed_docs,
                },
            )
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
        checked, _ = _finalize_allow_payload(
            role=decision.role,
            audit_id=audit_id,
            resource=decision.resource,
            reason=decision.reason,
            answer=reply,
            steps=[],
            table_data=None,
            hits=[],
            allowed_docs=allowed_docs,
            embed_backend=EMBED_MODEL,
            llm_used=llm_used,
            operator_id=operator_id,
        )
        yield ("final", checked)
        return

    q_lower = question.lower()
    crm_table, crm_summary = query_crm_context_for_question(decision.role, q_lower)
    is_forecast, horizon = (False, 1) if crm_table else detect_forecast_intent(q_lower)

    if is_forecast:
        hits: list[dict[str, Any]] = []
        embed_backend = "skipped"
    else:
        hits, embed_backend = await vector_search(
            question,
            top_k=max(1, min(int(top_k or 3), 5)),
            doc_type=doc_type,
            allowed_doc_types=allowed_docs,
            allowed_schema_relations=list(decision.allowed_schema_relations),
            role=decision.role,
            operator_id=operator_id,
        )
        hits = [h for h in hits if is_hit_visible_to_caller(decision.role, h, operator_id=operator_id)]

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
            clarification = (
                f'I don\'t have a category called "{cat_value}". '
                f"Available categories are: {', '.join(available_categories)}. "
                "Which category would you like to see?"
            )
            clarify_reason = f"Unknown category clarification under role '{decision.role}'."
        pre_steps = [
            {"label": f"RBAC Policy Check ({decision.role})", "status": "complete", "detail": f"Scope: {', '.join(allowed_docs)}"}
        ]
        if emit_meta:
            meta_check, meta_ok = _check_meta_gate(
                decision.role, table_data=None, hits=hits, operator_id=operator_id
            )
            if not meta_ok:
                yield ("final", meta_check)
                return
            yield (
                "meta",
                {
                    "route": "clarification",
                    "sources": _extract_sources(hits),
                    "steps": pre_steps,
                    "table": None,
                    "allowed_doc_types": allowed_docs,
                },
            )
        audit_id = log_audit_event(
            role=decision.role,
            action="rag_ask",
            resource=decision.resource,
            decision="ALLOW",
            reason=clarify_reason,
            request_detail=detail,
            result_count=0,
        )
        checked, _ = _finalize_allow_payload(
            role=decision.role,
            audit_id=audit_id,
            resource=decision.resource,
            reason=decision.reason,
            answer=clarification,
            steps=pre_steps,
            table_data=None,
            hits=hits,
            allowed_docs=allowed_docs,
            embed_backend=embed_backend,
            llm_used=CHAT_MODEL,
            operator_id=operator_id,
        )
        yield ("final", checked)
        return

    if is_forecast:
        metric = resolve_forecast_metric(
            q_lower,
            has_category=(cat_status == "match" and bool(cat_value)),
        )
        if metric is not None:
            sql_decision = evaluate_sql_access(decision.role, metric.sql_template)
            metric_role_ok = (not metric.allowed_roles) or (decision.role in metric.allowed_roles)
            cols_ok = (
                sql_decision.allowed
                and metric_role_ok
                and metric.value_column in sql_decision.projected_columns
                and metric.time_column in sql_decision.projected_columns
            )
            if not cols_ok:
                deny_reason = (
                    sql_decision.reason
                    if not sql_decision.allowed
                    else f"Role '{decision.role}' is denied forecast access to '{metric.value_column}' ({metric.id})."
                )
                log_audit_event(
                    role=decision.role,
                    action="sql_query",
                    resource=sql_decision.resource,
                    decision="DENY",
                    reason=deny_reason,
                    request_detail=detail,
                    result_count=0,
                )
                audit_id = log_audit_event(
                    role=decision.role,
                    action="forecast",
                    resource=f"forecast:{metric.id}",
                    decision="DENY",
                    reason=deny_reason,
                    request_detail=detail,
                    result_count=0,
                )
                checked = _build_deny_response(
                    role=decision.role,
                    resource=f"forecast:{metric.id}",
                    reason=deny_reason,
                    audit_id=audit_id,
                    step_label=f"RBAC Forecast Check ({decision.role})",
                    allowed_docs=allowed_docs,
                    embed_backend=embed_backend,
                    operator_id=operator_id,
                )
                yield ("final", checked)
                return

            cfg = get_domain_config()
            tmpl_cfg = cfg.sql_templates[metric.sql_template]
            fc_filter_values: dict[str, Any] | None = None
            if cat_status == "match" and cat_value and metric.filter_dimension:
                filter_col = tmpl_cfg.filter_column or cfg.category_dimensions[metric.filter_dimension].column
                fc_filter_values = {filter_col: cat_value}

            conn = get_connection()
            try:
                sql, columns, sql_params = build_projected_sql_with_params(
                    sql_decision.projected_columns,
                    metric.sql_template,
                    limit=None,
                    role=sql_decision.role,
                    filter_values=fc_filter_values,
                    months_limit=13,
                )
                raw_rows = rows_to_dicts(conn.execute(sql, sql_params).fetchall())
            finally:
                conn.close()

            raw_rows.sort(key=lambda r: str(r.get(metric.time_column) or ""))
            series = [
                (str(r.get(metric.time_column) or ""), float(r.get(metric.value_column) or 0.0))
                for r in raw_rows
                if r.get(metric.time_column)
            ]
            has_partial = is_newest_month_partial(series, today=date.today())
            partial_row = raw_rows[-1] if (has_partial and raw_rows) else None
            complete_rows = (raw_rows[:-1] if has_partial else raw_rows)[-12:]

            log_audit_event(
                role=decision.role,
                action="sql_query",
                resource=sql_decision.resource,
                decision="ALLOW",
                reason=sql_decision.reason,
                request_detail=detail,
                result_count=len(complete_rows),
            )

            fc = forecast_next_months(
                [float(r.get(metric.value_column) or 0.0) for r in complete_rows],
                horizon=horizon,
            )

            fc_scope = cat_value if (cat_status == "match" and cat_value) else None
            if fc.get("insufficient_data"):
                table_data = {
                    "query_id": metric.sql_template,
                    "title": f"{metric.label} History",
                    "columns": columns,
                    "rows": list(complete_rows),
                }
                pre_steps = [
                    {"label": f"RBAC Policy Check ({decision.role})", "status": "complete", "detail": f"Scope: {', '.join(allowed_docs)}"},
                    {"label": f"load_{metric.sql_template}", "status": "complete", "detail": f"{len(columns)} projected columns"},
                ]
                if emit_meta:
                    meta_check, meta_ok = _check_meta_gate(
                        decision.role, table_data=table_data, hits=[], operator_id=operator_id,
                        value_column=metric.value_column, scope_label=fc_scope,
                    )
                    if not meta_ok:
                        yield ("final", meta_check)
                        return
                    yield (
                        "meta",
                        {
                            "route": f"forecast:{metric.id}",
                            "sources": [],
                            "steps": pre_steps,
                            "table": table_data,
                            "blocks": meta_check.get("blocks", []),
                            "allowed_doc_types": allowed_docs,
                        },
                    )
                audit_id = log_audit_event(
                    role=decision.role,
                    action="forecast",
                    resource=f"forecast:{metric.id}",
                    decision="ALLOW",
                    reason=f"Insufficient complete months ({fc['months_used']}) for forecast.",
                    request_detail=detail,
                    result_count=len(complete_rows),
                )
                ans = (
                    f"Not enough complete monthly history to forecast {metric.label} "
                    f"(found {fc['months_used']} complete months; at least 4 are required). "
                    "Showing the available historical data only."
                )
                checked, _ = _finalize_allow_payload(
                    role=decision.role,
                    audit_id=audit_id,
                    resource=decision.resource,
                    reason=decision.reason,
                    answer=ans,
                    steps=pre_steps,
                    table_data=table_data,
                    hits=[],
                    allowed_docs=allowed_docs,
                    embed_backend=embed_backend,
                    llm_used=CHAT_MODEL,
                    operator_id=operator_id,
                    value_column=metric.value_column,
                    scope_label=fc_scope,
                )
                yield ("final", checked)
                return

            last_complete_ym = str(complete_rows[-1][metric.time_column])[:7]
            pred_months = [advance_month_ym(last_complete_ym, idx + 1) for idx in range(len(fc["forecast"]))]
            table_rows = list(complete_rows)
            for idx, pm in enumerate(pred_months):
                f_row: dict[str, Any] = {col: None for col in columns}
                f_row[metric.time_column] = f"{pm} (forecast)"
                f_row[metric.value_column] = fc["forecast"][idx]
                table_rows.append(f_row)

            table_data = {
                "query_id": metric.sql_template,
                "title": f"{metric.label} Forecast",
                "columns": columns,
                "rows": table_rows,
            }
            base0 = fc["forecast"][0]
            low0 = fc["low"][0]
            high0 = fc["high"][0]
            b0_str = format_metric_value(metric.value_column, base0)
            l0_str = format_metric_value(metric.value_column, low0)
            h0_str = format_metric_value(metric.value_column, high0)

            pre_steps = [
                {"label": f"RBAC Policy Check ({decision.role})", "status": "complete", "detail": f"Scope: {', '.join(allowed_docs)}"},
                {"label": f"load_{metric.sql_template}", "status": "complete", "detail": f"{len(columns)} projected columns"},
                {"label": f"Baseline Forecast ({metric.id})", "status": "complete", "detail": f"{', '.join(pred_months)}: {b0_str}"},
            ]
            if emit_meta:
                meta_check, meta_ok = _check_meta_gate(
                    decision.role, table_data=table_data, hits=[], operator_id=operator_id, forecast=fc,
                    value_column=metric.value_column, scope_label=fc_scope,
                )
                if not meta_ok:
                    yield ("final", meta_check)
                    return
                yield (
                    "meta",
                    {
                        "route": f"forecast:{metric.id}",
                        "sources": [],
                        "steps": pre_steps,
                        "table": table_data,
                        "blocks": meta_check.get("blocks", []),
                        "allowed_doc_types": allowed_docs,
                        "provenance": build_provenance(table_data, [], "skipped"),
                    },
                )

            computed_facts = compute_table_facts(
                {"query_id": metric.sql_template, "columns": columns, "rows": list(complete_rows)}
            )
            baseline_lines = [
                f"- {pred_months[i]}: {format_metric_value(metric.value_column, fc['forecast'][i])} "
                f"(range {format_metric_value(metric.value_column, fc['low'][i])} to "
                f"{format_metric_value(metric.value_column, fc['high'][i])})"
                for i in range(len(pred_months))
            ]
            partial_note = ""
            if partial_row is not None:
                p_ym = str(partial_row[metric.time_column])[:7]
                p_val = format_metric_value(metric.value_column, float(partial_row.get(metric.value_column) or 0.0))
                partial_note = f"Note: {p_ym} is partial (month to date: {p_val}) and excluded from the forecast fit."

            fc_ctx_parts = []
            if computed_facts:
                fc_ctx_parts.append(computed_facts)
            fc_ctx_parts.append(
                f"Baseline Forecast ({metric.label}, based on {fc['months_used']} complete months, "
                f"trend {fc['trend_pct_per_month']:+.2f}%/month):\n" + "\n".join(baseline_lines)
            )
            if partial_note:
                fc_ctx_parts.append(partial_note)
            fc_ctx_parts.append(f"SQL History ({metric.sql_template}, {len(complete_rows)} complete months): {json.dumps(complete_rows)}")

            llm_answer, llm_used = await ask_gemma_llm(
                role=decision.role,
                question=question,
                history=history or [],
                context_summary="\n\n".join(fc_ctx_parts),
                task="forecast",
            )

            scope_label = f"{cat_value} {metric.label}" if cat_value else metric.label
            pred_summary = "; ".join(
                f"{pred_months[i]}: {format_metric_value(metric.value_column, fc['forecast'][i])} "
                f"(range {format_metric_value(metric.value_column, fc['low'][i])} to "
                f"{format_metric_value(metric.value_column, fc['high'][i])})"
                for i in range(len(pred_months))
            )
            mtd_sentence = f" {partial_note}" if partial_note else ""
            forecast_fallback_answer = (
                f"Calculated baseline forecast for {scope_label} ({', '.join(pred_months)}): {pred_summary}, "
                f"reflecting a {fc['trend_pct_per_month']:+.2f}% monthly trend.{mtd_sentence} "
                f"Estimate based on {fc['months_used']} months of data; treat as indicative, not a guarantee."
            )

            if llm_answer:
                parsed_pred = parse_llm_prediction(llm_answer)
                final_answer = strip_prediction_line(llm_answer)
                out_of_range = (
                    parsed_pred is None
                    or (base0 > 0 and abs(parsed_pred - base0) / base0 > 0.40)
                    or (base0 == 0 and parsed_pred > 0)
                )
                if out_of_range:
                    note = (
                        "the model's figure was outside the expected range"
                        if parsed_pred is not None
                        else "no prediction figure could be parsed from the model reply"
                    )
                    final_answer = (
                        f"{final_answer}\n\n"
                        f"Calculated baseline: {b0_str} (range {l0_str} to {h0_str}). "
                        f"Note: {note}."
                    )
            else:
                final_answer = forecast_fallback_answer

            final_answer, num_check_status, num_step, _ = apply_number_grounding(
                answer=final_answer,
                is_model_answer=bool(llm_answer) and llm_used != "fallback",
                role=decision.role,
                question=question,
                table_data=table_data,
                computed_facts=computed_facts,
                forecast=fc,
                forecast_fallback_answer=forecast_fallback_answer,
                hits=[],
                operator_id=operator_id,
                resource=f"forecast:{metric.id}",
            )

            audit_id = log_audit_event(
                role=decision.role,
                action="forecast",
                resource=f"forecast:{metric.id}",
                decision="ALLOW",
                reason=f"Forecasted {metric.id} for {','.join(pred_months)} via {llm_used} ({fc['months_used']} months).",
                request_detail=detail,
                result_count=len(table_rows),
            )
            all_steps = [
                *pre_steps,
                {"label": f"LLM Answer · {llm_used}", "status": "complete", "detail": f"Forecast synthesis with {CHAT_MODEL}"},
            ]
            if num_step:
                all_steps.append(num_step)
            checked, _ = _finalize_allow_payload(
                role=decision.role,
                audit_id=audit_id,
                resource=decision.resource,
                reason=decision.reason,
                answer=final_answer,
                steps=all_steps,
                table_data=table_data,
                hits=[],
                allowed_docs=allowed_docs,
                embed_backend=embed_backend,
                llm_used=llm_used,
                operator_id=operator_id,
                provenance=build_provenance(table_data, [], num_check_status),
                forecast=fc,
                value_column=metric.value_column,
                scope_label=fc_scope,
            )
            yield ("final", checked)
            return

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
                    rows = _filter_partial_month_rows(rows, columns, auto_query_id, requested_months)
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

    pre_steps: list[dict[str, str]] = []
    if hits or table_data:
        pre_steps.append(
            {"label": f"RBAC Policy Check ({decision.role})", "status": "complete", "detail": f"Scope: {', '.join(allowed_docs)}"}
        )
    if hits:
        matched_keys = ", ".join(f"{h['doc_key']} ({h.get('similarity', h.get('score', 0)):.2f})" for h in hits[:3])
        pre_steps.append(
            {"label": f"Vector Search · {embed_backend} ({len(hits)} chunks)", "status": "complete", "detail": matched_keys}
        )
    if table_data:
        pre_steps.append(
            {"label": f"load_{table_data['query_id']}", "status": "complete", "detail": f"{len(table_data['columns'])} projected columns"}
        )

    non_fc_scope = cat_value if (cat_status == "match" and cat_value) else None
    chart_col = (
        choose_chart_column(
            question,
            [
                c
                for c in (table_data.get("columns") or [])
                if not c.endswith("_id") and not c.endswith("_pct") and not c.startswith("prev_")
            ],
        )
        if table_data
        else None
    )

    if emit_meta:
        meta_check, meta_ok = _check_meta_gate(
            decision.role, table_data=table_data, hits=hits, operator_id=operator_id,
            value_column=chart_col, scope_label=non_fc_scope,
        )
        if not meta_ok:
            yield ("final", meta_check)
            return

        route_label = (table_data or {}).get("query_id") or ("rag" if hits else "general")
        yield (
            "meta",
            {
                "route": route_label,
                "sources": _extract_sources(hits),
                "steps": pre_steps,
                "table": table_data,
                "blocks": meta_check.get("blocks", []),
                "allowed_doc_types": allowed_docs,
                "provenance": build_provenance(table_data, hits, "skipped"),
            },
        )

    computed_facts = ""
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

    use_fast_lookup = (
        is_fast_lookup_enabled()
        and not crm_table
        and bool(table_data and table_data.get("rows"))
        and is_simple_sql_lookup(question, table_data.get("query_id") if table_data else None)
        and bool(computed_facts)
    )

    if use_fast_lookup and table_data is not None:
        final_answer = build_deterministic_lookup_answer(table_data, computed_facts)
        llm_used = "deterministic-lookup"
        is_model_answer = False
    else:
        llm_answer, llm_used = await ask_gemma_llm(
            role=decision.role,
            question=question,
            history=history or [],
            context_summary="\n\n".join(ctx_parts),
            conversational_only=False,
        )
        is_model_answer = bool(llm_answer) and llm_used != "fallback"
        final_answer = llm_answer or synthesize_natural_answer(
            role=decision.role,
            question=question,
            table_data=table_data,
            hits=hits,
            crm_summary=crm_summary,
            crm_open_deals=crm_open_deals,
        )

    final_answer, num_check_status, num_step, was_replaced = apply_number_grounding(
        answer=final_answer,
        is_model_answer=is_model_answer,
        role=decision.role,
        question=question,
        table_data=table_data,
        computed_facts=computed_facts,
        forecast=None,
        hits=hits,
        crm_summary=crm_summary,
        crm_open_deals=crm_open_deals,
        operator_id=operator_id,
        resource=decision.resource,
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

    all_steps = list(pre_steps)
    if hits or table_data:
        if llm_used == "deterministic-lookup":
            all_steps.append(
                {"label": "Deterministic Lookup", "status": "complete", "detail": "Answered from computed SQL facts"}
            )
        else:
            all_steps.append(
                {"label": f"LLM Answer · {llm_used}", "status": "complete", "detail": f"Grounded synthesis with {CHAT_MODEL}"}
            )
    if num_step:
        all_steps.append(num_step)

    checked, blocks_ok = _finalize_allow_payload(
        role=decision.role,
        audit_id=audit_id,
        resource=decision.resource,
        reason=decision.reason,
        answer=final_answer,
        steps=all_steps,
        table_data=table_data,
        hits=hits,
        allowed_docs=allowed_docs,
        embed_backend=embed_backend,
        llm_used=llm_used,
        operator_id=operator_id,
        provenance=build_provenance(table_data, hits, num_check_status),
        value_column=chart_col,
        scope_label=non_fc_scope,
    )
    if blocks_ok and cache_key is not None and _should_cache_answer(
        question=question,
        history=history,
        is_forecast=False,
        crm_table=crm_table,
        llm_used=llm_used,
        table_data=table_data,
        checked_payload=checked,
        was_replaced=was_replaced,
    ):
        to_cache = copy.deepcopy(checked)
        to_cache.pop("audit_id", None)
        ANSWER_CACHE.set(cache_key, to_cache)
    yield ("final", checked)


async def enforce_rag_ask(
    *,
    role: str,
    question: str,
    doc_type: str | None = None,
    top_k: int = 3,
    operator_id: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Run the copilot pipeline and return the final Output-PEP-verified payload."""
    final_payload: dict[str, Any] | None = None
    async for kind, payload in _run_pipeline(
        role=role,
        question=question,
        doc_type=doc_type,
        top_k=top_k,
        operator_id=operator_id,
        history=history,
        emit_meta=False,
    ):
        if kind == "final":
            final_payload = payload
    assert final_payload is not None
    return final_payload


async def enforce_rag_ask_stream(
    *,
    role: str,
    question: str,
    doc_type: str | None = None,
    top_k: int = 3,
    operator_id: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> AsyncIterator[str]:
    """Two-phase NDJSON stream: meta (after PEP checks) -> answer (after Output PEP) -> done."""
    try:
        async for kind, payload in _run_pipeline(
            role=role,
            question=question,
            doc_type=doc_type,
            top_k=top_k,
            operator_id=operator_id,
            history=history,
            emit_meta=True,
        ):
            if kind == "meta":
                yield _ndjson_line({"event": "meta", **payload})
            elif kind == "final":
                if not payload.get("allowed") or payload.get("decision") != "ALLOW":
                    yield _ndjson_line({
                        "event": "answer",
                        "text": payload["answer"],
                        "decision": "DENY",
                        "audit_id": payload.get("audit_id"),
                        "steps": payload.get("steps", []),
                        "allowed_doc_types": [],
                    })
                else:
                    ans_event: dict[str, Any] = {
                        "event": "answer",
                        "text": payload["answer"],
                        "decision": payload.get("decision", "ALLOW"),
                        "audit_id": payload.get("audit_id"),
                        "steps": payload.get("steps", []),
                        "models": payload.get("models"),
                    }
                    if "provenance" in payload:
                        ans_event["provenance"] = payload["provenance"]
                    yield _ndjson_line(ans_event)
                yield _ndjson_line({"event": "done"})
                return
    except Exception as exc:
        yield _ndjson_line({"event": "error", "message": f"Stream failed: {type(exc).__name__}"})
