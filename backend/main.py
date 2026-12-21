"""FastAPI application bootstrap, CORS configuration, warm-up, and router registration."""
from __future__ import annotations

import asyncio
import logging
import os

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import ALL_ROUTERS
from .domain import get_domain_config
from .llm import (
    CHAT_MODEL,
    CHAT_TIMEOUT_SECONDS,
    OLLAMA_URL,
    embed_texts_async,
    trust_env_for_ollama,
)
from .policy.pdp import get_session_secret
from .vectorstore import ensure_rag_indexes

logger = logging.getLogger(__name__)
_BACKGROUND_TASKS: set[asyncio.Task[None]] = set()


def _get_allowed_origins() -> list[str]:
    raw = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip() and o.strip() != "*"]
    return origins or ["http://localhost:3000"]


app = FastAPI(
    title="CommerceCRM × Copilot-RAG Python Backend",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.on_event("startup")
def _validate_startup_config() -> None:
    get_session_secret()
    get_domain_config(reload=True)
    ensure_rag_indexes()


async def _warmup_ollama_models() -> None:
    try:
        await embed_texts_async(["warmup"])
    except Exception as exc:
        logger.warning("Ollama embed warmup skipped: %r", exc)

    try:
        async with httpx.AsyncClient(
            trust_env=trust_env_for_ollama(OLLAMA_URL),
            timeout=CHAT_TIMEOUT_SECONDS,
        ) as client:
            res = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": CHAT_MODEL,
                    "stream": False,
                    "think": False,
                    "keep_alive": "15m",
                    "options": {"num_predict": 1},
                    "messages": [{"role": "user", "content": "hi"}],
                },
            )
            if res.status_code != 200:
                logger.warning("Ollama chat warmup returned HTTP %s: %s", res.status_code, res.text[:200])
    except Exception as exc:
        logger.warning("Ollama chat warmup skipped: %r", exc)


@app.on_event("startup")
async def _schedule_ollama_warmup() -> None:
    task = asyncio.create_task(_warmup_ollama_models())
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)


for _router in ALL_ROUTERS:
    app.include_router(_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=os.getenv("PYTHON_BACKEND_HOST", "127.0.0.1"),
        port=int(os.getenv("PYTHON_BACKEND_PORT", "8000")),
        reload=False,
    )
