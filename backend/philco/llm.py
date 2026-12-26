"""Philco-specific Ollama chat client with law-firm system prompt."""
from __future__ import annotations

import logging

import httpx

from backend.llm.chat_client import CHAT_MAX_TOKENS, CHAT_MODEL, CHAT_TIMEOUT_SECONDS
from backend.llm.embedder import OLLAMA_URL, trust_env_for_ollama

logger = logging.getLogger("philco.llm")

PHILCO_SYSTEM_PROMPT = (
    "You are the Philco law-firm assistant. Answer only from the supplied "
    "handbook/passage/FAQ excerpts. If they do not contain the answer, say so. "
    "Never invent names, IDs, amounts or dates."
)


def build_philco_system_prompt(role: str, context_summary: str | None = None) -> str:
    ctx = context_summary or "No matching handbook, FAQ, or passage excerpts."
    return (
        f"{PHILCO_SYSTEM_PROMPT}\n"
        f'Caller role: "{role}".\n\n'
        f"Supplied Excerpts:\n{ctx}"
    )


async def ask_philco_llm(
    *,
    role: str,
    question: str,
    context_summary: str | None = None,
) -> tuple[str | None, str]:
    """Query Ollama /api/chat using Philco's law-firm system prompt."""
    trust_env = trust_env_for_ollama(OLLAMA_URL)
    system_content = build_philco_system_prompt(role, context_summary)
    messages = [
        {"role": "system", "content": system_content},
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
