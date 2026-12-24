"""Deterministic UI block builder and validator from Output-PEP-checked table_data."""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from .context import _format_fact_val, compute_structured_table_facts

logger = logging.getLogger(__name__)

_CURRENCY_TOKENS = ("sales", "revenue", "profit", "amount", "value", "price", "cost", "margin", "billed")
_PERCENT_TOKENS = ("pct", "percent", "rate", "margin_pct")
_NUMBER_RE = re.compile(r"[+-]?\$?\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?|[+-]?\$?\s*\d+(?:\.\d+)?")


def _infer_y_format(col: str) -> str:
    low = col.lower()
    if any(tok in low for tok in _CURRENCY_TOKENS):
        return "currency"
    if any(tok in low for tok in _PERCENT_TOKENS):
        return "percent"
    return "number"


def _human_col_label(col: str) -> str:
    return col.replace("_", " ").strip().title()


def _pick_primary_col(numeric_cols: list[str]) -> str:
    for preferred in (
        "net_merchandise_sales",
        "total_revenue",
        "total_sales",
        "total_amount",
        "total_gross_profit",
        "units_sold",
        "total_orders",
    ):
        if preferred in numeric_cols:
            return preferred
    return numeric_cols[0]


def _split_historical_and_forecast_rows(
    table_data: dict[str, Any],
    time_col: str | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = list(table_data.get("rows") or [])
    if not time_col:
        return table_data, []
    hist_rows: list[dict[str, Any]] = []
    fc_rows: list[dict[str, Any]] = []
    for r in rows:
        t_val = str(r.get(time_col) or "")
        if t_val.endswith(" (forecast)"):
            fc_rows.append(r)
        else:
            hist_rows.append(r)
    if not fc_rows:
        return table_data, []
    hist_table = {
        "query_id": table_data.get("query_id"),
        "title": table_data.get("title"),
        "columns": list(table_data.get("columns") or []),
        "rows": hist_rows,
    }
    return hist_table, fc_rows


def build_blocks(
    table_data: dict[str, Any] | None,
    forecast: dict[str, Any] | None = None,
    *,
    value_column: str | None = None,
    scope_label: str | None = None,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Build structured UI blocks strictly from PDP-projected table_data."""
    if not isinstance(table_data, dict):
        return []
    columns = list(table_data.get("columns") or [])
    rows = list(table_data.get("rows") or [])
    if not columns or not rows:
        return []

    # Determine time column using the same domain config / fallback rule as compute_structured_table_facts
    raw_structured = compute_structured_table_facts(table_data, today=today)
    time_col = raw_structured["time_col"] if raw_structured else None

    hist_table, fc_rows = _split_historical_and_forecast_rows(table_data, time_col)
    structured = compute_structured_table_facts(hist_table, today=today) if hist_table.get("rows") else None
    if not structured:
        # Still allow table block for non-numeric tables
        return [
            {
                "type": "table",
                "columns": columns,
                "rows": [{c: r.get(c) for c in columns} for r in rows[:50]],
            }
        ]

    numeric_cols: list[str] = structured["numeric_cols"]
    primary_col = value_column if (value_column and value_column in numeric_cols) else _pick_primary_col(numeric_cols)
    primary_metric = next((m for m in structured["metrics"] if m["column"] == primary_col), None)
    col_label = _human_col_label(primary_col)
    clean_scope = scope_label.strip() if isinstance(scope_label, str) and scope_label.strip() else None
    chart_title = f"{clean_scope} · {col_label}" if clean_scope else col_label

    blocks: list[dict[str, Any]] = []
    notices: list[dict[str, Any]] = []

    # 1. Metric cards (derived from shared compute_structured_table_facts)
    if primary_metric:
        if primary_metric["is_partial"]:
            partial_ym = (primary_metric.get("partial_month") or primary_metric["latest_month"])[:7]
            partial_v = (
                primary_metric["partial_val"]
                if primary_metric.get("partial_val") is not None
                else primary_metric["latest_val"]
            )
            blocks.append(
                {
                    "type": "metric",
                    "label": f"Month to date ({partial_ym})",
                    "value": _format_fact_val(primary_col, partial_v),
                    "detail": "partial month, not compared",
                    "tone": "neutral",
                }
            )
        else:
            blocks.append(
                {
                    "type": "metric",
                    "label": f"Latest {col_label}",
                    "value": _format_fact_val(primary_col, primary_metric["latest_val"]),
                    "detail": primary_metric["latest_label"],
                    "tone": "neutral",
                }
            )
        if primary_metric["mom_diff"] is not None and primary_metric["mom_pct"] is not None:
            diff = primary_metric["mom_diff"]
            pct = primary_metric["mom_pct"]
            sign = "+" if diff >= 0 else ""
            tone = "up" if diff > 0 else ("down" if diff < 0 else "neutral")
            mom_to = (primary_metric.get("mom_to_month") or primary_metric["latest_month"])[:7]
            blocks.append(
                {
                    "type": "metric",
                    "label": "MoM Change",
                    "value": f"{sign}{pct:.2f}%",
                    "detail": f"{primary_metric['prev_month'][:7]} -> {mom_to} ({sign}{_format_fact_val(primary_col, diff)})",
                    "tone": tone,
                }
            )
        if not primary_metric["is_unique_count"] and primary_metric["best_month"] is not None:
            blocks.append(
                {
                    "type": "metric",
                    "label": "Best Month",
                    "value": _format_fact_val(primary_col, primary_metric["best_val"]),
                    "detail": primary_metric["best_month"][:7],
                    "tone": "up",
                }
            )
            if primary_metric["is_avg_like"]:
                avg_base = re.sub(r"^(?:Avg|Average)\s+", "", col_label, flags=re.I)
                agg_label = f"Average {avg_base}"
                agg_val = primary_metric["avg_val"]
                agg_detail = (
                    f"{len(primary_metric['completed_months'])} complete months"
                    if primary_metric["is_partial"]
                    else f"{len(structured['ordered_months'])} months"
                )
            else:
                total_base = re.sub(r"^Total\s+", "", col_label, flags=re.I)
                agg_label = f"Total {total_base}"
                agg_val = primary_metric["total_val"]
                agg_detail = (
                    f"{len(structured['ordered_months'])} months (incl. month to date)"
                    if primary_metric["is_partial"]
                    else f"{len(structured['ordered_months'])} months"
                )
            blocks.append(
                {
                    "type": "metric",
                    "label": agg_label,
                    "value": _format_fact_val(primary_col, agg_val),
                    "detail": agg_detail,
                    "tone": "neutral",
                }
            )

    # 2. Line chart for time-series tables (>= 3 points, max 24 points; exclude partial month)
    chart_has_forecast = False
    if time_col and primary_metric:
        ordered_months: list[str] = structured["ordered_months"]
        by_month: dict[str, dict[str, float]] = structured["by_month"]
        is_partial = bool(primary_metric["is_partial"])

        chart_months = ordered_months[:-1] if is_partial else ordered_months
        if is_partial:
            partial_ym = ordered_months[-1][:7]
            notices.append(
                {
                    "type": "notice",
                    "tone": "info",
                    "text": f"{partial_ym} is a partial month and is excluded from the chart.",
                }
            )

        points: list[dict[str, Any]] = [
            {
                "x": m[:7],
                "y": round(float(by_month[m][primary_col]), 2),
                "forecast": False,
            }
            for m in chart_months
        ]
        fc_lows = list((forecast or {}).get("low") or [])
        fc_highs = list((forecast or {}).get("high") or [])
        for idx, fr in enumerate(fc_rows):
            raw_m = str(fr.get(time_col) or "")
            label_m = raw_m.replace(" (forecast)", "").strip()[:7]
            val = fr.get(primary_col)
            if label_m and isinstance(val, (int, float)) and not isinstance(val, bool):
                pt: dict[str, Any] = {
                    "x": label_m,
                    "y": round(float(val), 2),
                    "forecast": True,
                }
                if idx < len(fc_lows) and idx < len(fc_highs):
                    pt["low"] = round(float(fc_lows[idx]), 2)
                    pt["high"] = round(float(fc_highs[idx]), 2)
                points.append(pt)

        if len(points) >= 3:
            chart_has_forecast = any(p.get("forecast") for p in points)
            blocks.append(
                {
                    "type": "line_chart",
                    "title": chart_title,
                    "x": time_col,
                    "series": [{"name": primary_col, "points": points[-24:]}],
                    "y_format": _infer_y_format(primary_col),
                }
            )

    if chart_has_forecast and forecast and not forecast.get("insufficient_data"):
        months_used = int(forecast.get("months_used") or 0)
        notices.append(
            {
                "type": "notice",
                "tone": "info",
                "text": f"Forecast is a trend estimate from {months_used} complete months; treat it as indicative.",
            }
        )

    # 3. Bar chart for categorical + numeric tables (top 10 sorted descending, >= 2 rows)
    ranked_cats = structured["ranked_cats"]
    if ranked_cats and len(ranked_cats) >= 2:
        bar_points = [
            {"x": cat, "y": round(float(vals[primary_col]), 2)}
            for cat, vals in ranked_cats[:10]
        ]
        blocks.append(
            {
                "type": "bar_chart",
                "title": chart_title,
                "x": "category_name",
                "series": [{"name": primary_col, "points": bar_points}],
                "y_format": _infer_y_format(primary_col),
            }
        )
    elif not time_col and len(rows) >= 2:
        cat_col = next(
            (
                c
                for c in columns
                if not c.endswith("_id")
                and c not in numeric_cols
                and any(isinstance(r.get(c), str) and str(r.get(c)).strip() for r in rows)
            ),
            None,
        )
        if cat_col:
            agg: dict[str, float] = {}
            for r in rows:
                k = str(r.get(cat_col) or "").strip()
                v = r.get(primary_col)
                if k and isinstance(v, (int, float)) and not isinstance(v, bool):
                    agg[k] = agg.get(k, 0.0) + float(v)
            if len(agg) >= 2:
                top_items = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)[:10]
                blocks.append(
                    {
                        "type": "bar_chart",
                        "title": chart_title,
                        "x": cat_col,
                        "series": [
                            {
                                "name": primary_col,
                                "points": [{"x": k, "y": round(v, 2)} for k, v in top_items],
                            }
                        ],
                        "y_format": _infer_y_format(primary_col),
                    }
                )

    # 4. Notices
    blocks.extend(notices)

    # 5. Table block (max 50 rows, projected columns only)
    blocks.append(
        {
            "type": "table",
            "columns": columns,
            "rows": [{c: r.get(c) for c in columns} for r in rows[:50]],
        }
    )

    return blocks


def _extract_numeric_tokens(text: str) -> list[float]:
    vals: list[float] = []
    for m in _NUMBER_RE.finditer(text or ""):
        cleaned = m.group(0).replace("$", "").replace(",", "").strip()
        if not cleaned:
            continue
        try:
            vals.append(float(cleaned))
        except ValueError:
            continue
    return vals


def _float_in_set(val: float, allowed: list[float]) -> bool:
    for a in allowed:
        if abs(val - a) <= max(0.05, 0.005 * abs(a)):
            return True
    return False


def validate_blocks(
    blocks: list[dict[str, Any]],
    table_data: dict[str, Any] | None,
    *,
    forecast: dict[str, Any] | None = None,
    today: date | None = None,
) -> bool:
    """Validate that every block uses only projected columns and table-derived values."""
    try:
        if not blocks:
            return True
        if not isinstance(table_data, dict):
            return False
        allowed_cols = set(table_data.get("columns") or [])
        rows = list(table_data.get("rows") or [])
        if not allowed_cols or not rows:
            return False

        raw_structured = compute_structured_table_facts(table_data, today=today)
        time_col = raw_structured["time_col"] if raw_structured else None
        hist_table, _ = _split_historical_and_forecast_rows(table_data, time_col)
        structured = compute_structured_table_facts(hist_table, today=today) if hist_table.get("rows") else None

        allowed_nums: list[float] = [float(len(rows))]
        allowed_labels: set[str] = set()

        for r in rows:
            if not isinstance(r, dict):
                continue
            for k, v in r.items():
                if k not in allowed_cols:
                    continue
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    allowed_nums.append(float(v))
                elif isinstance(v, str) and v.strip():
                    s = v.strip()
                    allowed_labels.add(s)
                    allowed_labels.add(s.replace(" (forecast)", "").strip()[:7])
                    allowed_labels.add(s[:7])

        if structured:
            allowed_nums.append(float(len(structured["ordered_months"])))
            for m_vals in structured["by_month"].values():
                for v in m_vals.values():
                    allowed_nums.append(float(v))
            for m in structured["metrics"]:
                for key in ("latest_val", "partial_val", "mom_diff", "mom_pct", "total_val", "avg_val", "best_val", "worst_val"):
                    v = m.get(key)
                    if isinstance(v, (int, float)):
                        allowed_nums.append(float(v))
            for cat, vals in structured["ranked_cats"]:
                allowed_labels.add(cat)
                for v in vals.values():
                    allowed_nums.append(float(v))

        # Also allow aggregated totals for non-time categorical tables
        for col in allowed_cols:
            if not col.endswith("_id") and any(isinstance(r.get(col), str) for r in rows):
                for num_col in allowed_cols:
                    if any(isinstance(r.get(num_col), (int, float)) and not isinstance(r.get(num_col), bool) for r in rows):
                        agg: dict[str, float] = {}
                        for r in rows:
                            k = str(r.get(col) or "").strip()
                            v = r.get(num_col)
                            if k and isinstance(v, (int, float)) and not isinstance(v, bool):
                                agg[k] = agg.get(k, 0.0) + float(v)
                        allowed_nums.extend(agg.values())

        allowed_col_labels: set[str] = set()
        for c in allowed_cols:
            lbl = _human_col_label(c).lower()
            allowed_col_labels.add(lbl)
            allowed_col_labels.add(re.sub(r"^total\s+", "", lbl, flags=re.I))
            allowed_col_labels.add(re.sub(r"^(?:avg|average)\s+", "", lbl, flags=re.I))

        fc_lows = list((forecast or {}).get("low") or [])
        fc_highs = list((forecast or {}).get("high") or [])

        for b in blocks:
            if not isinstance(b, dict):
                return False
            btype = b.get("type")
            if btype == "table":
                b_cols = b.get("columns") or []
                if not set(b_cols).issubset(allowed_cols):
                    return False
                if len(b.get("rows") or []) > 50:
                    return False
            elif btype in ("line_chart", "bar_chart"):
                x_col = b.get("x")
                if x_col not in allowed_cols:
                    return False
                for s in b.get("series") or []:
                    if s.get("name") not in allowed_cols:
                        return False
                    fc_idx = 0
                    for pt in s.get("points") or []:
                        if str(pt.get("x") or "") not in allowed_labels:
                            return False
                        y_val = pt.get("y")
                        if not isinstance(y_val, (int, float)) or not _float_in_set(float(y_val), allowed_nums):
                            return False
                        has_low = "low" in pt
                        has_high = "high" in pt
                        if has_low or has_high:
                            if not pt.get("forecast") or not forecast or not (has_low and has_high):
                                return False
                            if fc_idx >= len(fc_lows) or fc_idx >= len(fc_highs):
                                return False
                            low_val = pt.get("low")
                            high_val = pt.get("high")
                            if not isinstance(low_val, (int, float)) or not isinstance(high_val, (int, float)):
                                return False
                            if not _float_in_set(float(low_val), [float(fc_lows[fc_idx])]):
                                return False
                            if not _float_in_set(float(high_val), [float(fc_highs[fc_idx])]):
                                return False
                        if pt.get("forecast"):
                            fc_idx += 1
            elif btype == "metric":
                label = str(b.get("label") or "").lower()
                # Check that any column referenced in label is an allowed column
                if label.startswith(("latest ", "total ", "average ")):
                    col_part = label.split(" ", 1)[1]
                    if col_part not in allowed_col_labels:
                        return False
                elif label.startswith("month to date (") and label.endswith(")"):
                    ym_part = label[len("month to date ("):-1].strip()
                    if ym_part not in allowed_labels:
                        return False
                elif label not in {"mom change", "best month"}:
                    return False
                for num in _extract_numeric_tokens(str(b.get("value") or "")):
                    if not _float_in_set(num, allowed_nums):
                        return False
            elif btype == "notice":
                continue
            else:
                return False

        return True
    except Exception as exc:
        logger.warning("Block validation failed: %r", exc)
        return False


def attach_blocks_to_payload(
    payload: dict[str, Any],
    *,
    forecast: dict[str, Any] | None = None,
    value_column: str | None = None,
    scope_label: str | None = None,
    today: date | None = None,
) -> bool:
    """Attach validated blocks to an Output-PEP-approved ALLOW payload; return False if validation failed."""
    if not isinstance(payload, dict) or not payload.get("allowed") or payload.get("decision") != "ALLOW":
        if isinstance(payload, dict):
            payload["blocks"] = []
        return True
    table_data = payload.get("table")
    if not table_data or not isinstance(table_data, dict) or not table_data.get("rows"):
        payload["blocks"] = []
        return True
    blocks = build_blocks(
        table_data,
        forecast=forecast,
        value_column=value_column,
        scope_label=scope_label,
        today=today,
    )
    if not validate_blocks(blocks, table_data, forecast=forecast, today=today):
        logger.warning("Built blocks failed validation for query_id=%r; falling back to empty blocks.", table_data.get("query_id"))
        payload["blocks"] = []
        return False
    payload["blocks"] = blocks
    return True
