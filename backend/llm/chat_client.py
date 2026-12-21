"""Shared Ollama chat completion client."""
from __future__ import annotations

import logging
import os

import httpx

from .embedder import OLLAMA_URL, trust_env_for_ollama

logger = logging.getLogger(__name__)

CHAT_MODEL = os.getenv("CHAT_MODEL", "gemma4:e4b")
CHAT_TIMEOUT_SECONDS = float(os.getenv("CHAT_TIMEOUT_SECONDS", "90"))
CHAT_MAX_TOKENS = int(os.getenv("CHAT_MAX_TOKENS", "150"))


async def ask_gemma_llm(
    *,
    role: str,
    question: str,
    history: list[dict[str, str]],
    context_summary: str | None = None,
    conversational_only: bool = False,
) -> tuple[str | None, str]:
    """Query Ollama chat completion API cleanly bypassing localhost proxies."""
    trust_env = trust_env_for_ollama(OLLAMA_URL)

    if conversational_only:
        system_content = (
            f'You are Commerce & CRM AI powered by {CHAT_MODEL} inside a company CRM + E-Commerce workspace. '
            f'The user has active RBAC role "{role}". Reply naturally, warmly, and concisely in 1-3 short sentences '
            "like a helpful teammate. Do NOT dump tables, SKUs, or statistics unless the user asks for them."
        )
    else:
        system_content = (
            f'You are Commerce & CRM AI inside an enterprise e-commerce + CRM app. The active user has RBAC role "{role}". '
            "Answer clearly, concisely, and naturally using ONLY the retrieved RBAC-authorized context and SQL rows below. "
            "Cite concrete SKUs, figures, or deal names when directly relevant, and never invent or leak restricted fields "
            "outside the caller's role. "
            "The user can already see the data table, so do NOT repeat its rows. "
            "Use the 'Computed facts' block directly when stating best, worst, latest, month-over-month change, or totals—"
            "do not recalculate extremes yourself. Never use backslashes or markdown escapes (like \\$) in numbers. "
            "Instead give a 2-4 sentence summary: the overall trend, the best and worst "
            "month, and one useful insight.\n\n"
            f"Authorized Context:\n{context_summary or 'No additional database records matched.'}"
        )

    messages = [
        {"role": "system", "content": system_content},
        *[{"role": h.get("sender", "user"), "content": h.get("text", "")} for h in history[-6:]],
        {"role": "user", "content": question},
    ]

    try:
        async with httpx.AsyncClient(trust_env=trust_env, timeout=CHAT_TIMEOUT_SECONDS) as client:
            res = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": CHAT_MODEL,
                    "stream": False,
                    "think": False,
                    "keep_alive": "15m",
                    "options": {"num_predict": CHAT_MAX_TOKENS, "temperature": 0.25},
                    "messages": messages,
                },
            )
            if res.status_code != 200:
                logger.warning("Ollama /api/chat returned HTTP %s: %s", res.status_code, res.text[:300])
                return None, "fallback"
            content = (res.json().get("message") or {}).get("content", "").strip().replace("\\$", "$")
            if content:
                return content, CHAT_MODEL
            logger.warning("Ollama /api/chat returned empty content for model %s", CHAT_MODEL)
            return None, "fallback"
    except Exception as exc:
        logger.warning("Ollama /api/chat request failed: %s", repr(exc))
        return None, "fallback"
