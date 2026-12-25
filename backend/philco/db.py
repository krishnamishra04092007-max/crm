"""PostgreSQL ConnectionPool and role-scoped transaction helpers for Philco."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg import sql
from psycopg_pool import ConnectionPool

from .config import get_app_database_url

ALLOWED_ROLES = frozenset({"manager", "hr", "intern"})

_pool: ConnectionPool | None = None


def verify_app_connection(conn: psycopg.Connection) -> None:
    """Refuse startup if connected as superuser, bypassrls, or anything other than philco_app."""
    row = conn.execute(
        "SELECT current_user, r.rolsuper, r.rolbypassrls "
        "FROM pg_roles r WHERE r.rolname = current_user"
    ).fetchone()
    if not row:
        raise RuntimeError("Unable to inspect current_user role privileges.")
    user, is_super, is_bypass = row[0], bool(row[1]), bool(row[2])
    if user != "philco_app":
        raise RuntimeError(f"Philco API must connect as philco_app, got {user!r}.")
    if is_super or is_bypass:
        raise RuntimeError("Philco API refuses to run with rolsuper or rolbypassrls.")


def init_pool() -> ConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    dsn = get_app_database_url()
    pool = ConnectionPool(conninfo=dsn, min_size=1, max_size=10, open=True)
    with pool.connection() as conn:
        verify_app_connection(conn)
    _pool = pool
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def get_pool() -> ConnectionPool:
    if _pool is None:
        return init_pool()
    return _pool


@contextmanager
def scoped(role: str) -> Iterator[psycopg.Connection]:
    """Open a transaction with SET LOCAL ROLE philco_<role> and 10s statement timeout."""
    if role not in ALLOWED_ROLES:
        raise ValueError(f"Unsupported Philco role: {role!r}")
    pool = get_pool()
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(f"philco_{role}")))
            conn.execute("SET LOCAL statement_timeout = '10s'")
            yield conn


@contextmanager
def system() -> Iterator[psycopg.Connection]:
    """Open a transaction without SET ROLE for philco.app_user and philco.audit_log only."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '10s'")
            yield conn
