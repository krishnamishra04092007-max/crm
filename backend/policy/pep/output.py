"""Output PEP boundary (Phase 3 passthrough; Phase 4 enforces role output checks)."""
from __future__ import annotations

from typing import Any


def enforce_output_policy(role: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate/redact LLM answers, tables, and hits against role (implemented in Phase 4)."""
    return payload
