"""FastAPI application bootstrap, CORS configuration, and router registration."""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import ALL_ROUTERS
from .policy.pdp import get_session_secret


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
