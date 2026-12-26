"""Pure-Python ID and number grounding checks for Philco copilot responses."""
from __future__ import annotations

import re

_ENTITY_ID_RE = re.compile(r"\b(?:T-\d{6}|CL-\d{5}|MAT-\d{5})\b")
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{1,2}(?:-\d{1,2})?\b")
_LIST_NUM_RE = re.compile(r"(?m)^\s*\d+[.)]\s+")
_ORDINAL_RE = re.compile(r"\b\d+(?:st|nd|rd|th)\b", re.I)
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?\$?\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?|\$?\s*\d+(?:\.\d+)?)\s*([KMBkmb]|%)?(?![A-Za-z0-9_])"
)
_SUFFIX_MULT = {"k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}


def find_ungrounded_ids(text: str, retrieved_ids: set[str]) -> list[str]:
    if not text:
        return []
    found = _ENTITY_ID_RE.findall(text)
    return sorted({eid for eid in found if eid not in retrieved_ids})


def _extract_numbers(text: str, *, ignore_harmless: bool) -> list[tuple[str, float]]:
    if not text:
        return []
    cleaned = _ENTITY_ID_RE.sub(" ", text)
    if ignore_harmless:
        cleaned = _LIST_NUM_RE.sub(" ", cleaned)
        cleaned = _ISO_DATE_RE.sub(" ", cleaned)
        cleaned = _ORDINAL_RE.sub(" ", cleaned)

    out: list[tuple[str, float]] = []
    for m in _NUMBER_RE.finditer(cleaned):
        raw_num = m.group(1) or ""
        suffix = (m.group(2) or "").strip()
        num_str = raw_num.replace("$", "").replace(",", "").strip()
        if not num_str:
            continue
        try:
            val = float(num_str)
        except ValueError:
            continue
        if suffix.lower() in _SUFFIX_MULT:
            val *= _SUFFIX_MULT[suffix.lower()]
        if ignore_harmless:
            is_plain_int = "$" not in raw_num and not suffix and "." not in num_str and val.is_integer()
            if is_plain_int:
                iv = int(abs(val))
                if (1990 <= iv <= 2100) or (0 <= iv <= 10):
                    continue
        out.append((m.group(0).strip(), val))
    return out


def find_ungrounded_numbers(
    answer_text: str,
    facts_text: str,
    extra_numbers: list[float] | None = None,
) -> list[str]:
    allowed = [val for _, val in _extract_numbers(facts_text, ignore_harmless=False)]
    if extra_numbers:
        allowed.extend(float(x) for x in extra_numbers)

    ungrounded: list[str] = []
    for raw, val in _extract_numbers(answer_text, ignore_harmless=True):
        matched = False
        for a in allowed:
            if abs(val - a) <= max(1.0, 0.005 * abs(a)):
                matched = True
                break
        if not matched:
            ungrounded.append(raw)
    return ungrounded
