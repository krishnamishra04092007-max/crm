from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env", override=False)

_ROLE_MAP = {
    "intern": "philco_intern",
    "hr": "philco_hr",
    "manager": "philco_manager",
}

_INIT_LOCK = threading.Lock()
_AUDIT_INITIALIZED = False

_AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS public.audit_logs (
    audit_id BIGSERIAL PRIMARY KEY,
    event_ts TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    request_detail TEXT NOT NULL DEFAULT '',
    result_count INTEGER NOT NULL DEFAULT 0
);
"""


def get_database_url() -> str:
    dsn = (os.getenv("PHILCO_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()
    if dsn:
        return dsn
    pw = os.getenv("PHILCO_PG_PASSWORD", "").strip()
    base = "host=127.0.0.1 port=55476 dbname=philco_dev user=philco_bootstrap"
    return f"{base} password={pw}" if pw else base


def get_db_path() -> str:
    """Return a redacted PostgreSQL connection string for health/status reporting."""
    dsn = get_database_url()
    return re.sub(r"(password\s*=\s*)([^\s]+)", r"\1***", dsn, flags=re.IGNORECASE)


def _ensure_audit_table(conn: psycopg.Connection[Any]) -> None:
    global _AUDIT_INITIALIZED
    if _AUDIT_INITIALIZED:
        return
    with _INIT_LOCK:
        if _AUDIT_INITIALIZED:
            return
        conn.execute(_AUDIT_DDL)
        conn.commit()
        _AUDIT_INITIALIZED = True


def get_connection(*, role: str | None = None, ensure_audit: bool = True) -> psycopg.Connection[dict[str, Any]]:
    """Open a PostgreSQL connection to Philco, optionally switching to a scoped RLS role."""
    conn = psycopg.connect(get_database_url(), row_factory=dict_row, connect_timeout=8)
    if ensure_audit and not _AUDIT_INITIALIZED:
        try:
            _ensure_audit_table(conn)
        except Exception:
            conn.rollback()
    if role:
        pg_role = _ROLE_MAP.get(role.strip().lower())
        if not pg_role:
            conn.close()
            raise ValueError(f"Unknown Philco PostgreSQL role mapping for '{role}'.")
        conn.execute(psycopg.sql.SQL("SET ROLE {}").format(psycopg.sql.Identifier(pg_role)))
    return conn


def rows_to_dicts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def row_to_dict(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None
