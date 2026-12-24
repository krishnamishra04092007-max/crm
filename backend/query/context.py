"""SQL templates, projected SQL builder, CRM context queries, and deterministic fallback synthesis."""
from __future__ import annotations

import logging
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from ..crm.repositories import mask_email, mask_text_pii
from ..db.client import get_connection, rows_to_dicts
from ..domain import ForecastMetricConfig, get_domain_config, resolve_domain_config_path
from ..policy.pdp import evaluate_crm_access
from .forecast import is_newest_month_partial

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
            "group_by": tmpl.group_by,
            "order_by": tmpl.order_by,
            "outer_order_by": tmpl.outer_order_by,
            "time_column": tmpl.time_column,
            "filter_column": tmpl.filter_column,
            "category_dimension": tmpl.category_dimension,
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


def build_projected_sql_with_params(
    projected_columns: list[str],
    query_id: str,
    limit: int | None = None,
    *,
    role: str | None = None,
    filter_values: dict[str, Any] | None = None,
    months_limit: int | None = None,
) -> tuple[str, list[str], list[Any]]:
    """Build projected SELECT SQL and bound parameters solely from PDP-authorized column aliases."""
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

    where_parts: list[str] = []
    params: list[Any] = []
    if tmpl["where_clause"]:
        where_parts.append(tmpl["where_clause"])
    if filter_values:
        for col_alias, val in filter_values.items():
            if col_alias not in col_map:
                raise ValueError(f"Unknown filter column '{col_alias}' for SQL template '{query_id}'.")
            where_parts.append(f"{col_map[col_alias]} = ?")
            params.append(val)

    time_col = tmpl.get("time_column") or ""
    if months_limit and tmpl.get("group_by") and time_col and time_col in col_map:
        t_expr = col_map[time_col]
        where_parts.append(
            f"{t_expr} IN (SELECT DISTINCT {t_expr} FROM {tmpl['from_clause']} ORDER BY {t_expr} DESC LIMIT ?)"
        )
        params.append(max(1, min(int(months_limit), 24)))
        row_limit = max(1, min(int(limit), 200)) if limit else tmpl["default_limit"]
    else:
        effective_limit = limit or months_limit
        row_limit = max(1, min(int(effective_limit), 200)) if effective_limit else tmpl["default_limit"]

    where_sql = f" WHERE {' AND '.join(where_parts)}" if where_parts else ""
    group_sql = f" GROUP BY {tmpl['group_by']}" if tmpl.get("group_by") else ""
    inner_sql = (
        f"SELECT {', '.join(select_parts)} FROM {tmpl['from_clause']}"
        f"{where_sql}{group_sql} ORDER BY {tmpl['order_by']} LIMIT {row_limit}"
    )
    if tmpl.get("outer_order_by"):
        sql = f"SELECT * FROM ({inner_sql}) ORDER BY {tmpl['outer_order_by']}"
    else:
        sql = inner_sql
    return sql, columns, params


def build_projected_sql(
    projected_columns: list[str],
    query_id: str,
    limit: int | None = None,
    *,
    role: str | None = None,
) -> tuple[str, list[str]]:
    """Build projected SELECT SQL solely from the column aliases authorized by the PDP."""
    sql, columns, _ = build_projected_sql_with_params(projected_columns, query_id, limit, role=role)
    return sql, columns


def parse_month_window(q_lower: str) -> tuple[int | None, bool]:
    """Return (months_count, exclude_partial_current_month)."""
    has_this = bool(re.search(r"\b(?:this|current)\s+month\b", q_lower))
    has_compare = bool(re.search(r"\b(?:compare|comparison|vs|versus|against|including|with)\b", q_lower))
    last_month_pat = r"\b(?:last|past|previous)\s+months?(?:'s|’s)?\b|\blast-?month\b"
    m_n = re.search(r"\b(?:last|past|previous|recent)\s+(\d+)\s+months?\b", q_lower)
    if has_this:
        if has_compare and m_n:
            return max(1, min(int(m_n.group(1)), 24)) + 1, False
        if has_compare and re.search(last_month_pat, q_lower):
            return 2, False
        return 1, False
    if re.search(last_month_pat, q_lower):
        return 1, True
    if m_n:
        return max(1, min(int(m_n.group(1)), 24)), True
    m2 = re.search(r"\b(\d+)\s+months?\b", q_lower)
    if m2:
        return max(1, min(int(m2.group(1)), 24)), False
    return None, False


def parse_requested_months(q_lower: str) -> int | None:
    months, _ = parse_month_window(q_lower)
    return months


def _fetch_category_values(dim_name: str) -> list[str]:
    cfg = get_domain_config()
    dim = cfg.category_dimensions.get(dim_name)
    if not dim:
        return []
    if dim.values:
        return list(dim.values)
    conn = get_connection()
    try:
        rows = conn.execute(f"SELECT DISTINCT {dim.column} FROM {dim.table} ORDER BY {dim.column} ASC").fetchall()
        return [str(r[0]) for r in rows if r and r[0] is not None]
    finally:
        conn.close()


def _get_category_synonyms(dim_name: str, categories: list[str]) -> dict[str, tuple[str, ...]]:
    cfg = get_domain_config()
    dim = cfg.category_dimensions.get(dim_name)
    if not dim or not dim.synonyms:
        return {}
    valid = set(categories)
    resolved: dict[str, tuple[str, ...]] = {}
    for cat, syns in dim.synonyms.items():
        if cat not in valid:
            logger.warning(
                "Ignoring synonyms for unknown category %r in dimension %r.",
                cat,
                dim_name,
            )
            continue
        resolved[cat] = syns
    return resolved


_NON_CATEGORY_NOUNS: frozenset[str] = frozenset(
    {
        "monthly", "total", "overall", "net", "gross", "product", "products", "annual", "yearly",
        "quarterly", "weekly", "daily", "recent", "last", "this", "current", "previous", "past",
        "best", "top", "worst", "all", "every", "each", "by", "the", "our", "my", "company",
        "ecommerce", "store", "catalog", "category", "categories", "type", "types", "segment",
        "segments", "channel", "channels", "trend", "trends", "summary", "overview", "report",
        "performance", "growth", "revenue", "sales", "unit", "units", "price", "margin", "profit",
        "cost", "order", "orders", "item", "items", "month", "months", "year", "years", "quarter",
        "day", "days", "what", "which", "how", "show", "tell", "list", "give", "compare",
        "was", "were", "are", "has", "have", "had", "did", "does", "can", "will", "would",
        "could", "should", "get", "see", "about", "with", "from", "into", "more", "less",
        "high", "low", "new", "old", "some", "any", "that", "these", "those", "their", "your",
        "and", "for", "not", "but", "much", "many",
        "different", "various", "several", "other", "others", "kinds", "kind", "sorts", "sort",
        "next", "future", "expected", "predict", "prediction", "forecast", "projection", "going", "forward",
        "of", "in", "on", "at", "to", "a", "an", "or",
    }
)


_CATEGORY_FILLER_WORDS: frozenset[str] = frozenset({"and", "or", "the", "of", "for", "in", "by"})


def _token_in_question(tok: str, q_lower: str) -> bool:
    if len(tok) <= 3:
        return bool(re.search(rf"\b{re.escape(tok)}\b", q_lower))
    stem = tok[:-1] if tok.endswith("s") and len(tok) >= 5 else tok
    return bool(re.search(rf"\b{re.escape(stem)}(?:es|s)?\b", q_lower))


def _score_category_matches(
    q_lower: str,
    categories: list[str],
    synonyms_by_cat: dict[str, tuple[str, ...]] | None = None,
) -> list[tuple[str, int]]:
    scored: list[tuple[str, int]] = []
    syn_map = synonyms_by_cat or {}
    for cat in categories:
        cat_norm = cat.lower()
        variants = {cat_norm, cat_norm.replace("&", "and"), cat_norm.replace("and", "&")}
        if any(re.search(rf"\b{re.escape(v)}\b", q_lower) for v in variants):
            scored.append((cat, 1000))
            continue

        tokens = [
            t
            for t in re.split(r"[^a-z0-9]+", cat_norm)
            if len(t) >= 2 and t not in _CATEGORY_FILLER_WORDS
        ]
        score = 0
        matched_terms: set[str] = set()
        for tok in tokens:
            if _token_in_question(tok, q_lower):
                score += 1
                matched_terms.add(tok)

        for syn in syn_map.get(cat, ()):
            syn_norm = syn.strip().lower()
            if not syn_norm or syn_norm in matched_terms:
                continue
            if " " in syn_norm:
                if re.search(rf"\b{re.escape(syn_norm)}\b", q_lower):
                    score += 1
                    matched_terms.add(syn_norm)
            elif _token_in_question(syn_norm, q_lower):
                score += 1
                matched_terms.add(syn_norm)

        if score > 0:
            scored.append((cat, score))
    return scored


def _match_category_name(
    q_lower: str,
    categories: list[str],
    synonyms_by_cat: dict[str, tuple[str, ...]] | None = None,
) -> str | None:
    scored = _score_category_matches(q_lower, categories, synonyms_by_cat=synonyms_by_cat)
    if not scored:
        return None
    top_score = max(s for _, s in scored)
    top_cats = [c for c, s in scored if s == top_score]
    return top_cats[0] if len(top_cats) == 1 else None


def detect_category_intent(
    question: str,
    *,
    dim_name: str = "product_category",
) -> tuple[str, str | None, list[str]]:
    """Detect whether the question targets a known category, an ambiguous tie, an unknown category, or none."""
    categories = _fetch_category_values(dim_name)
    if not categories:
        return "none", None, []

    synonyms_by_cat = _get_category_synonyms(dim_name, categories)
    q_lower = question.lower()
    scored = _score_category_matches(q_lower, categories, synonyms_by_cat=synonyms_by_cat)
    if scored:
        top_score = max(s for _, s in scored)
        top_cats = [c for c, s in scored if s == top_score]
        if len(top_cats) > 1:
            return "ambiguous", None, top_cats
        return "match", top_cats[0], categories

    # If the question matches another explicit SQL template (excluding generic sales/catalog/category_sales_summary) or CRM, do not treat as unknown category
    explicit_qid = match_sql_template_for_question(q_lower)
    if explicit_qid in {
        "promotions_overview",
        "inventory_levels",
        "price_history",
        "product_reviews_summary",
        "customer_pii",
        "payment_transactions",
        "audit_logs_view",
        "orders_line_items",
    }:
        return "none", None, categories

    for pat in (
        r"\b(?:sales|revenue)\s+(?:in|for|of|by)\s+([a-z0-9\s-]+)",
        r"\bcategory\s+(?:called\s+|named\s+)?([a-z0-9\s-]+)",
        r"([a-z0-9\s-]+?)\s+(?:sales|revenue|category)\b",
    ):
        m = re.search(pat, q_lower)
        if m:
            words = re.findall(r"[a-z][a-z0-9-]{2,}", m.group(1))
            for candidate in words:
                if candidate not in _NON_CATEGORY_NOUNS and not candidate.isdigit():
                    return "unknown", candidate, categories

    return "none", None, categories


def _format_fact_val(col: str, val: float) -> str:
    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    if any(tok in col for tok in ("sales", "revenue", "profit", "amount", "value", "price", "cost", "margin", "billed")):
        return f"{sign}${abs_val:,.2f}"
    if float(abs_val).is_integer():
        return f"{sign}{int(abs_val):,}"
    return f"{sign}{abs_val:,.2f}"


def compute_structured_table_facts(
    table_data: dict[str, Any] | None, *, today: date | None = None
) -> dict[str, Any] | None:
    """Compute structured best/worst/latest/MoM/total facts strictly from allowed columns."""
    if not table_data or not table_data.get("rows"):
        return None

    rows: list[dict[str, Any]] = table_data["rows"]
    columns: list[str] = list(table_data.get("columns") or [])
    if not columns:
        return None

    cfg = get_domain_config()
    qid = str(table_data.get("query_id") or "")
    tmpl = cfg.sql_templates.get(qid)
    time_col = (tmpl.time_column if tmpl and tmpl.time_column in columns else None) or (
        "sales_month" if "sales_month" in columns else None
    )

    numeric_cols = [
        c
        for c in columns
        if not c.endswith("_id")
        and not c.endswith("_pct")
        and not c.startswith("prev_")
        and any(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) for r in rows)
    ]
    if not numeric_cols:
        return None

    ref_day = today or date.today()
    ordered_months: list[str] = []
    by_month: dict[str, dict[str, float]] = {}
    metrics: list[dict[str, Any]] = []

    if time_col:
        for r in rows:
            m_val = str(r.get(time_col) or "")
            if not m_val:
                continue
            bucket = by_month.setdefault(m_val, {c: 0.0 for c in numeric_cols})
            counts = by_month[m_val].setdefault("_cnt", 0)  # type: ignore[arg-type]
            by_month[m_val]["_cnt"] = counts + 1
            for c in numeric_cols:
                v = r.get(c)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    bucket[c] += float(v)

        ordered_months = sorted(by_month.keys())
        if ordered_months:
            for m_key in ordered_months:
                cnt = by_month[m_key].pop("_cnt", 1)
                if cnt > 1:
                    for c in numeric_cols:
                        if c.startswith(("avg_", "min_", "max_")):
                            by_month[m_key][c] = by_month[m_key][c] / cnt

            latest_month = ordered_months[-1]
            for c in numeric_cols:
                series = [(m, by_month[m][c]) for m in ordered_months]
                is_partial = is_newest_month_partial(series, today=ref_day)
                completed_months = ordered_months[:-1] if (is_partial and len(ordered_months) > 1) else ordered_months
                is_unique_count = c.startswith("unique_")
                is_avg_like = c.startswith(("avg_", "min_", "max_"))
                latest_val = by_month[latest_month][c]
                latest_label = f"{latest_month[:7]} (month to date (partial))" if is_partial else latest_month[:7]

                prev_month: str | None = None
                mom_to_month: str | None = None
                mom_diff: float | None = None
                mom_pct: float | None = None
                partial_month: str | None = latest_month if is_partial else None
                partial_val: float | None = latest_val if is_partial else None
                if is_partial:
                    if len(ordered_months) >= 3 and len(completed_months) >= 2:
                        prev_month = completed_months[-2]
                        mom_to_month = completed_months[-1]
                        prev_val = by_month[prev_month][c]
                        curr_val = by_month[mom_to_month][c]
                        mom_diff = curr_val - prev_val
                        mom_pct = ((mom_diff / prev_val) * 100.0) if prev_val else 0.0
                elif len(ordered_months) >= 2:
                    prev_month = ordered_months[-2]
                    mom_to_month = latest_month
                    prev_val = by_month[prev_month][c]
                    mom_diff = latest_val - prev_val
                    mom_pct = ((mom_diff / prev_val) * 100.0) if prev_val else 0.0

                if is_unique_count:
                    metrics.append(
                        {
                            "column": c,
                            "is_unique_count": True,
                            "is_avg_like": is_avg_like,
                            "is_partial": is_partial,
                            "partial_month": partial_month,
                            "partial_val": partial_val,
                            "latest_month": latest_month,
                            "latest_label": latest_label,
                            "latest_val": latest_val,
                            "prev_month": prev_month,
                            "mom_to_month": mom_to_month,
                            "mom_diff": mom_diff,
                            "mom_pct": mom_pct,
                            "total_val": None,
                            "avg_val": None,
                            "best_month": None,
                            "best_val": None,
                            "worst_month": None,
                            "worst_val": None,
                            "completed_months": completed_months,
                        }
                    )
                    continue

                total_val = sum(by_month[m][c] for m in ordered_months)
                avg_months = completed_months if is_partial else ordered_months
                avg_val = sum(by_month[m][c] for m in avg_months) / len(avg_months)
                best_m = max(completed_months, key=lambda m: by_month[m][c])
                worst_m = min(completed_months, key=lambda m: by_month[m][c])
                metrics.append(
                    {
                        "column": c,
                        "is_unique_count": False,
                        "is_avg_like": is_avg_like,
                        "is_partial": is_partial,
                        "partial_month": partial_month,
                        "partial_val": partial_val,
                        "latest_month": latest_month,
                        "latest_label": latest_label,
                        "latest_val": latest_val,
                        "prev_month": prev_month,
                        "mom_to_month": mom_to_month,
                        "mom_diff": mom_diff,
                        "mom_pct": mom_pct,
                        "total_val": total_val,
                        "avg_val": avg_val,
                        "best_month": best_m,
                        "best_val": by_month[best_m][c],
                        "worst_month": worst_m,
                        "worst_val": by_month[worst_m][c],
                        "completed_months": completed_months,
                    }
                )

    ranked_cats: list[tuple[str, dict[str, float]]] = []
    if "category_name" in columns:
        cat_totals: dict[str, dict[str, float]] = {}
        for r in rows:
            cat = str(r.get("category_name") or "")
            if not cat:
                continue
            cb = cat_totals.setdefault(cat, {c: 0.0 for c in numeric_cols})
            for c in numeric_cols:
                v = r.get(c)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cb[c] += float(v)
        if len(cat_totals) > 1:
            primary = "total_revenue" if "total_revenue" in numeric_cols else numeric_cols[0]
            ranked_cats = sorted(cat_totals.items(), key=lambda kv: kv[1][primary], reverse=True)

    return {
        "query_id": qid,
        "columns": columns,
        "time_col": time_col,
        "numeric_cols": numeric_cols,
        "ordered_months": ordered_months,
        "by_month": by_month,
        "metrics": metrics,
        "ranked_cats": ranked_cats,
    }


def compute_table_facts(table_data: dict[str, Any] | None, *, today: date | None = None) -> str:
    """Compute best/worst/latest/MoM/total facts strictly from allowed columns in table_data."""
    structured = compute_structured_table_facts(table_data, today=today)
    if not structured:
        return ""

    numeric_cols: list[str] = structured["numeric_cols"]
    lines: list[str] = ["Computed facts (use these exact figures; do not recalculate extremes yourself):"]

    for m in structured["metrics"]:
        c = m["column"]
        mom_str = ""
        if m["prev_month"] is not None and m["mom_diff"] is not None and m["mom_pct"] is not None:
            sign = "+" if m["mom_diff"] >= 0 else ""
            mom_to = (m.get("mom_to_month") or m["latest_month"])[:7]
            if m["is_partial"]:
                mom_str = (
                    f"; MoM change ({m['prev_month'][:7]} -> {mom_to}, complete months): "
                    f"{sign}{_format_fact_val(c, m['mom_diff'])} ({sign}{m['mom_pct']:.2f}%)"
                )
            else:
                mom_str = (
                    f"; MoM change ({m['prev_month'][:7]} -> {mom_to}): "
                    f"{sign}{_format_fact_val(c, m['mom_diff'])} ({sign}{m['mom_pct']:.2f}%)"
                )

        if m["is_partial"]:
            partial_ym = (m.get("partial_month") or m["latest_month"])[:7]
            partial_v = m["partial_val"] if m.get("partial_val") is not None else m["latest_val"]
            partial_str = f"month to date, partial={partial_ym} ({_format_fact_val(c, partial_v)})"
            if m["is_unique_count"]:
                lines.append(f"- {c}: {partial_str}{mom_str}.")
                continue
            agg_label = (
                f"average (complete months)={_format_fact_val(c, m['avg_val'])}"
                if m["is_avg_like"]
                else f"total (incl. month to date)={_format_fact_val(c, m['total_val'])}"
            )
            lines.append(
                f"- {c}: {agg_label}; "
                f"best month={m['best_month'][:7]} ({_format_fact_val(c, m['best_val'])}); "
                f"worst month={m['worst_month'][:7]} ({_format_fact_val(c, m['worst_val'])}); "
                f"{partial_str}{mom_str}."
            )
            continue

        if m["is_unique_count"]:
            lines.append(
                f"- {c}: latest={m['latest_label']} ({_format_fact_val(c, m['latest_val'])}){mom_str}."
            )
            continue

        agg_label = (
            f"average={_format_fact_val(c, m['avg_val'])}"
            if m["is_avg_like"]
            else f"total={_format_fact_val(c, m['total_val'])}"
        )
        lines.append(
            f"- {c}: {agg_label}; "
            f"best month={m['best_month'][:7]} ({_format_fact_val(c, m['best_val'])}); "
            f"worst month={m['worst_month'][:7]} ({_format_fact_val(c, m['worst_val'])}); "
            f"latest={m['latest_label']} ({_format_fact_val(c, m['latest_val'])}){mom_str}."
        )

    if structured["ranked_cats"]:
        cat_summary = "; ".join(
            f"{cat}: " + ", ".join(f"{c}={_format_fact_val(c, vals[c])}" for c in numeric_cols)
            for cat, vals in structured["ranked_cats"]
        )
        lines.append(f"- per-category totals: {cat_summary}.")

    return "\n".join(lines) if len(lines) > 1 else ""


def match_sql_template_for_question(q_lower: str) -> str | None:
    _sync_query_context_from_config()
    for query_id, pattern in _ROUTER_PATTERNS:
        if pattern.search(q_lower):
            return query_id
    return None


_FORECAST_INTENT_RE = re.compile(
    r"\b(?:predict|prediction|forecast|projection|next\s+month|next\s+quarter|"
    r"next\s+\d+\s+months?|expected\s+sales|going\s+forward)\b",
    re.I,
)


def detect_forecast_intent(q_lower: str) -> tuple[bool, int]:
    """Return (is_forecast, horizon_months capped at 3)."""
    if not _FORECAST_INTENT_RE.search(q_lower):
        return False, 1
    if re.search(r"\bnext\s+quarter\b", q_lower):
        return True, 3
    m = re.search(r"\bnext\s+(\d+)\s+months?\b", q_lower)
    if m:
        return True, max(1, min(int(m.group(1)), 3))
    return True, 1


def resolve_forecast_metric(
    q_lower: str,
    *,
    has_category: bool,
    category_dim: str = "product_category",
) -> ForecastMetricConfig | None:
    """Resolve the best matching ForecastMetricConfig from the active domain config."""
    cfg = get_domain_config()
    if not cfg.forecast_metrics:
        return None
    all_metrics = list(cfg.forecast_metrics.values())
    if has_category:
        candidates = [m for m in all_metrics if m.filter_dimension == category_dim] or all_metrics
    else:
        candidates = [m for m in all_metrics if not m.filter_dimension] or all_metrics

    best_metric: ForecastMetricConfig | None = None
    best_score = 0
    for m in candidates:
        score = 0
        for alias in (*m.aliases, m.label.lower(), m.id.lower()):
            a_norm = alias.strip().lower()
            if a_norm and re.search(rf"\b{re.escape(a_norm)}\b", q_lower):
                score += len(a_norm.split())
        if score > best_score:
            best_score = score
            best_metric = m
    if best_metric is not None:
        return best_metric

    for m in candidates:
        if any(tok in f"{m.id} {m.label} {m.value_column}".lower() for tok in ("revenue", "sales", "billed")):
            return m
    return candidates[0]


def choose_chart_column(question: str, numeric_cols: list[str]) -> str | None:
    """Pick the numeric column most relevant to the question, or None for default."""
    if not question or not numeric_cols:
        return None
    q_lower = question.lower()
    cfg = get_domain_config()
    best_col: str | None = None
    best_score = 0

    for m in cfg.forecast_metrics.values():
        if m.value_column not in numeric_cols:
            continue
        for alias in (*m.aliases, m.label.lower(), m.id.lower()):
            a_norm = alias.strip().lower()
            if a_norm and re.search(rf"\b{re.escape(a_norm)}\b", q_lower):
                score = len(a_norm.split()) + 1
                if score > best_score:
                    best_score = score
                    best_col = m.value_column

    for col in numeric_cols:
        label = col.replace("_", " ").strip().lower()
        candidates = {col.lower(), label}
        if label.startswith("total "):
            candidates.add(label[6:].strip())
        if label.startswith("avg "):
            candidates.add(label[4:].strip())
            candidates.add("average " + label[4:].strip())
        for cand in candidates:
            if cand and re.search(rf"\b{re.escape(cand)}\b", q_lower):
                score = len(cand.split())
                if score > best_score:
                    best_score = score
                    best_col = col

    return best_col


def format_metric_value(col: str, val: float) -> str:
    return _format_fact_val(col, val)


def parse_llm_prediction(text: str) -> float | None:
    """Extract the model's predicted number from a forecast response."""
    if not text:
        return None
    m_line = re.search(r"PREDICTION\s*:\s*\$?\s*([\d,]+(?:\.\d+)?)", text, re.I)
    if m_line:
        try:
            return float(m_line.group(1).replace(",", ""))
        except ValueError:
            pass
    m_pred = re.search(
        r"\b(?:predict(?:ed|ion|s)?|forecast(?:ed|s)?|expect(?:ed|s)?)\b[^$\d\n]{0,45}\$?\s*([\d,]+(?:\.\d+)?)",
        text,
        re.I,
    )
    if m_pred:
        try:
            return float(m_pred.group(1).replace(",", ""))
        except ValueError:
            pass
    return None


def strip_prediction_line(text: str) -> str:
    """Remove the internal 'PREDICTION: <number>' marker from visible forecast text."""
    if not text:
        return ""
    cleaned = re.sub(r"(?im)^\s*PREDICTION\s*:\s*\$?\s*[\d,]+(?:\.\d+)?[^\r\n]*\r?\n?", "", text)
    cleaned = re.sub(r"(?im)[ \t]*PREDICTION\s*:\s*\$?\s*[\d,]+(?:\.\d+)?[^\r\n]*", "", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


_COMPLEX_ANALYSIS_RE = re.compile(
    r"\b(?:analyze|analyse|explain|why|trend|trends|insight|insights|compare|comparing|comparison|summarize|summarise|summary)\b",
    re.I,
)
_SIMPLE_LOOKUP_RE = re.compile(
    r"^\s*(?:show|list|display|get|give)\b|\b(?:best|top|highest|peak|worst|lowest|bottom|"
    r"total|sum|overall|how\s+much|how\s+many|latest|mom|month[- ]over[- ]month)\b",
    re.I,
)


def is_fast_lookup_enabled() -> bool:
    """Return whether deterministic fast lookup answers are enabled via FAST_LOOKUP_ENABLED."""
    return os.getenv("FAST_LOOKUP_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


def is_simple_sql_lookup(question: str, query_id: str | None) -> bool:
    """Return True when a SQL analytics question is a plain lookup that does not need an LLM."""
    if not query_id:
        return False
    cfg = get_domain_config()
    tmpl = cfg.sql_templates.get(query_id)
    if not tmpl or not tmpl.time_column:
        return False
    if _COMPLEX_ANALYSIS_RE.search(question):
        return False
    return bool(_SIMPLE_LOOKUP_RE.search(question))


def build_deterministic_lookup_answer(table_data: dict[str, Any], computed_facts: str) -> str:
    """Format a deterministic answer directly from computed SQL analytics facts."""
    title = str(table_data.get("title") or table_data.get("query_id") or "Analytics").strip()
    row_count = len(table_data.get("rows") or [])
    fact_lines = [
        line.strip()
        for line in computed_facts.splitlines()
        if line.strip().startswith("- ")
    ]
    if not fact_lines:
        return f"Here are the {row_count} matching records for {title}."
    formatted: list[str] = []
    for line in fact_lines:
        body = line[2:]
        if ":" in body:
            metric_key, rest = body.split(":", 1)
            label = metric_key.strip().replace("_", " ")
            formatted.append(f"- **{label}**: {rest.strip()}")
        else:
            formatted.append(f"- {body}")
    return f"Here is the {title} summary ({row_count} rows):\n" + "\n".join(formatted)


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
