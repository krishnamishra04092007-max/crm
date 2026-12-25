"""Configuration helpers for the Philco API."""
from __future__ import annotations

import os


def get_app_database_url() -> str:
    dsn = os.environ.get("PHILCO_APP_DATABASE_URL", "").strip()
    if not dsn:
        raise RuntimeError("PHILCO_APP_DATABASE_URL must be set for the Philco API.")
    return dsn


def get_session_secret() -> bytes:
    secret = os.environ.get("PHILCO_SESSION_SECRET", "").strip()
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("PHILCO_SESSION_SECRET must be set to at least 32 bytes.")
    return secret.encode("utf-8")


def get_cookie_secure() -> bool:
    return os.environ.get("PHILCO_COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes"}


def get_allowed_origins() -> list[str]:
    raw = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5174")
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    if "http://localhost:5174" not in origins:
        origins.append("http://localhost:5174")
    return origins
