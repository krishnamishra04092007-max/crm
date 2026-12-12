"""Shared Ollama chat completion client (`gemma4:12b`)."""
from __future__ import annotations

import os

import httpx

from .embedder import OLLAMA_URL, trust_env_for_ollama

CHAT_MODEL = os.getenv("CHAT_MODEL", "gemma4:12b")


async def ask_gemma_llm(
    *,
    role: str,
    question: str,
    history: list[dict[str, str]],
    context_summary: str | None = None,
    conversational_only: bool = False,
) -> tuple[str | None, str]:
    """Query Ollama `gemma4:12b` cleanly bypassing localhost proxies."""
    trust_env = trust_env_for_ollama(OLLAMA_URL)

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
