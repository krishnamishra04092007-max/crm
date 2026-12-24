"""Fast deterministic number-grounding verification and provenance builder."""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from typing import Any

from ..audit.logger import log_audit_event
from ..policy.pdp import evaluate_rag_output
from .context import build_deterministic_lookup_answer, synthesize_natural_answer

logger = logging.getLogger(__name__)

_MONTH_NAMES = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)

# Patterns stripped before extracting numeric claims from model answers
_LIST_NUMBER_RE = re.compile(r"(?m)^\s*\d+[.)]\s+")
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{1,2}(?:-\d{1,2})?\b")
_MONTH_DAY_YEAR_RE = re.compile(
    rf"\b{_MONTH_NAMES}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*\d{{4}})?\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_NAMES}(?:\s+\d{{4}})?\b|\b{_MONTH_NAMES}\s+\d{{4}}\b",
    re.I,
)
_ORDINAL_RE = re.compile(r"\b\d+(?:st|nd|rd|th)\b", re.I)

# Matches numbers with optional $, sign, commas, decimals, K/M/B suffix, or %
_NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?\$?\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?|\$?\s*\d+(?:\.\d+)?)\s*([KMBkmb]|%)?(?![A-Za-z0-9_])"
)

_SUFFIX_MULT = {
    "k": 1_000.0,
    "m": 1_000_000.0,
    "b": 1_000_000_000.0,
}


@dataclass(frozen=True)
class GroundingResult:
    ok: bool
    ungrounded: list[str]


def get_number_check_mode() -> str:
    """Return NUMBER_CHECK_MODE: 'replace' (default), 'warn', or 'off'."""
    raw = os.getenv("NUMBER_CHECK_MODE", "replace").strip().lower()
    if raw in {"replace", "warn", "off"}:
        return raw
    return "replace"


def _extract_numbers(text: str, *, ignore_harmless: bool) -> list[tuple[str, float, bool]]:
    """Return list of (raw_token, numeric_value, is_percentage)."""
    if not text:
        return []
    cleaned = text
    if ignore_harmless:
        cleaned = _LIST_NUMBER_RE.sub(" ", cleaned)
        cleaned = _ISO_DATE_RE.sub(" ", cleaned)
        cleaned = _MONTH_DAY_YEAR_RE.sub(" ", cleaned)
        cleaned = _ORDINAL_RE.sub(" ", cleaned)

    results: list[tuple[str, float, bool]] = []
    for m in _NUMBER_TOKEN_RE.finditer(cleaned):
        num_part = m.group(1) or ""
        suffix = (m.group(2) or "").strip()
        raw_full = m.group(0).strip()

        has_dollar = "$" in num_part
        num_str = num_part.replace("$", "").replace(",", "").strip()
        if not num_str:
            continue
        try:
            val = float(num_str)
        except ValueError:
            continue

        is_pct = suffix == "%"
        if suffix.lower() in _SUFFIX_MULT:
            val *= _SUFFIX_MULT[suffix.lower()]

        if ignore_harmless:
            # Ignore years 1990-2100 when plain integer (no $, no %, no K/M/B, no decimal)
            is_plain_int = (
                not has_dollar
                and not is_pct
                and not suffix
                and "." not in num_str
                and val.is_integer()
            )
            if is_plain_int:
                iv = int(abs(val))
                if 1990 <= iv <= 2100:
                    continue
                if 0 <= iv <= 10:
                    continue

        results.append((raw_full, val, is_pct))
    return results


def _numbers_match(ans_val: float, ans_is_pct: bool, allowed_val: float, allowed_is_pct: bool) -> bool:
    if not ans_is_pct and allowed_is_pct:
        return False
    a = abs(ans_val)
    b = abs(allowed_val)
    if ans_val * allowed_val < 0 and abs(ans_val - allowed_val) > 1.0:
        return False
    if b < 100.0 and abs(ans_val - allowed_val) <= 1.0:
        return True
    if a < 100.0 and abs(ans_val - allowed_val) <= 1.0:
        return True
    denom = max(b, 1e-9)
    return abs(ans_val - allowed_val) / denom <= 0.005


def check_number_grounding(
    answer: str,
    table_data: dict[str, Any] | None,
    computed_facts: str,
    forecast: dict[str, Any] | None = None,
    hits: list[dict[str, Any]] | None = None,
) -> GroundingResult:
    """Verify numeric claims in `answer` against table_data, computed_facts, forecast, and hits."""
    try:
        if not answer:
            return GroundingResult(ok=True, ungrounded=[])

        allowed: list[tuple[float, bool]] = []

        if table_data and table_data.get("rows"):
            rows = table_data["rows"]
            allowed.append((float(len(rows)), False))
            for r in rows:
                if not isinstance(r, dict):
                    continue
                for v in r.values():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        allowed.append((float(v), False))

        if computed_facts:
            for _, val, is_pct in _extract_numbers(computed_facts, ignore_harmless=False):
                allowed.append((val, is_pct))

        forecast_baselines: list[float] = []
        if forecast and not forecast.get("insufficient_data"):
            for key in ("forecast", "low", "high"):
                for v in forecast.get(key) or []:
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        allowed.append((float(v), False))
                        if key == "forecast":
                            forecast_baselines.append(float(v))
            if isinstance(forecast.get("trend_pct_per_month"), (int, float)):
                allowed.append((float(forecast["trend_pct_per_month"]), True))
            if isinstance(forecast.get("months_used"), (int, float)):
                allowed.append((float(forecast["months_used"]), False))

        if hits:
            for h in hits:
                content = str((h or {}).get("content") or "")
                for _, val, is_pct in _extract_numbers(content, ignore_harmless=False):
                    allowed.append((val, is_pct))

        claims = _extract_numbers(answer, ignore_harmless=True)
        ungrounded: list[str] = []
        for raw_tok, ans_val, ans_is_pct in claims:
            matched = any(
                _numbers_match(ans_val, ans_is_pct, al_val, al_pct)
                for al_val, al_pct in allowed
            )
            if not matched and forecast_baselines and not ans_is_pct:
                matched = any(
                    0.6 * b <= ans_val <= 1.4 * b
                    for b in forecast_baselines
                    if b >= 0
                )
            if not matched and raw_tok not in ungrounded:
                ungrounded.append(raw_tok)

        return GroundingResult(ok=len(ungrounded) == 0, ungrounded=ungrounded)
    except Exception as exc:
        logger.warning("Number grounding check failed open: %r", exc)
        return GroundingResult(ok=True, ungrounded=[])


def build_provenance(
    table_data: dict[str, Any] | None,
    hits: list[dict[str, Any]] | None,
    number_check: str,
) -> dict[str, Any]:
    """Build provenance metadata strictly from PDP-projected table_data and hits."""
    prov: dict[str, Any] = {
        "query_id": table_data.get("query_id") if table_data else None,
        "columns": list(table_data.get("columns") or []) if table_data else [],
        "row_count": len(table_data.get("rows") or []) if table_data else 0,
        "chunks": [str(h["doc_key"]) for h in (hits or []) if isinstance(h, dict) and h.get("doc_key")],
        "number_check": number_check,
    }
    citations: list[dict[str, Any]] = []
    seen_cite: set[tuple[str, int, int, str]] = set()
    for h in hits or []:
        if not isinstance(h, dict) or h.get("doc_type") != "uploaded_pdf":
            continue
        meta = h.get("metadata") if isinstance(h.get("metadata"), dict) else {}
        doc_id = str(meta.get("doc_id") or "")
        filename = str(meta.get("filename") or "")
        page_start = int(meta.get("page_start") or 1)
        page_end = int(meta.get("page_end") or page_start)
        section_path = str(meta.get("section_path") or "")
        if not doc_id and not filename:
            continue
        key = (doc_id, page_start, page_end, section_path)
        if key in seen_cite:
            continue
        seen_cite.add(key)
        citations.append(
            {
                "doc_id": doc_id,
                "filename": filename,
                "page_start": page_start,
                "page_end": page_end,
                "section_path": section_path,
            }
        )
    if citations:
        prov["citations"] = citations
    return prov


def apply_number_grounding(
    *,
    answer: str,
    is_model_answer: bool,
    role: str,
    question: str,
    table_data: dict[str, Any] | None,
    computed_facts: str,
    forecast: dict[str, Any] | None = None,
    forecast_fallback_answer: str | None = None,
    hits: list[dict[str, Any]] | None = None,
    crm_summary: str = "",
    crm_open_deals: dict[str, Any] | None = None,
    operator_id: str | None = None,
    resource: str = "rag",
) -> tuple[str, str, dict[str, str] | None, bool]:
    """Run number grounding on model answers; return (final_answer, status, step, was_replaced)."""
    mode = get_number_check_mode()
    if not is_model_answer or mode == "off":
        return answer, "skipped", None, False

    # Never mask an Output PEP violation: let enforce_output_policy deny leaked content.
    try:
        if not evaluate_rag_output(role, answer=answer, table=table_data, hits=hits).allowed:
            return answer, "skipped", None, False
    except Exception:
        return answer, "skipped", None, False

    res = check_number_grounding(
        answer,
        table_data,
        computed_facts,
        forecast=forecast,
        hits=hits,
    )
    if res.ok:
        return (
            answer,
            "passed",
            {"label": "Number check", "status": "complete", "detail": "All figures found in the data"},
            False,
        )

    if mode == "warn":
        warned = f"{answer}\n\nNote: some figures could not be verified against the data."
        return (
            warned,
            "skipped",
            {"label": "Number check", "status": "complete", "detail": f"Unverified figures: {', '.join(res.ungrounded[:3])}"},
            False,
        )

    # mode == "replace"
    if forecast is not None and forecast_fallback_answer:
        replaced = forecast_fallback_answer
    elif computed_facts and table_data:
        replaced = build_deterministic_lookup_answer(table_data, computed_facts)
    else:
        replaced = synthesize_natural_answer(
            role=role,
            question=question,
            table_data=table_data,
            hits=hits or [],
            crm_summary=crm_summary,
            crm_open_deals=crm_open_deals or {"cnt": 0, "val": 0.0},
        )

    detail = f"[{operator_id}] {question}" if operator_id else question
    log_audit_event(
        role=role,
        action="number_check",
        resource=resource,
        decision="ALLOW",
        reason="number check replaced answer",
        request_detail=detail,
        result_count=len(res.ungrounded),
    )
    step = {
        "label": "Number check",
        "status": "replaced",
        "detail": f"Replaced answer: figures not found in data: {', '.join(res.ungrounded[:3])}",
    }
    return replaced, "replaced", step, True
