from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DATABASE_DIR = ROOT_DIR / "database"
DB_PATH = DATABASE_DIR / "ecommerce_crm.sqlite"
SCHEMA_PATH = DATABASE_DIR / "schema.sql"

_INIT_LOCK = threading.Lock()
_INITIALIZED_PATH: Path | None = None


def get_db_path() -> Path:
    override = os.getenv("CRM_DB_PATH", "").strip()
    return Path(override) if override else DB_PATH


def get_connection() -> sqlite3.Connection:
    """Open a WAL-mode SQLite connection to the sole database/ecommerce_crm.sqlite (or CRM_DB_PATH in tests)."""
    global _INITIALIZED_PATH
    active_path = get_db_path()
    active_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(active_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")

    if _INITIALIZED_PATH != active_path:
        with _INIT_LOCK:
            if _INITIALIZED_PATH != active_path:
                if SCHEMA_PATH.is_file():
                    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
                    conn.executescript(schema_sql)
                existing_cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(rag_chunks)").fetchall()
                }
                for col_name, col_def in (
                    ("content_hash", "TEXT NOT NULL DEFAULT ''"),
                    ("embedding_model", "TEXT NOT NULL DEFAULT ''"),
                    ("embedding_json", "TEXT NOT NULL DEFAULT ''"),
                ):
                    if col_name not in existing_cols:
                        conn.execute(f"ALTER TABLE rag_chunks ADD COLUMN {col_name} {col_def}")
                row = conn.execute("SELECT COUNT(*) AS cnt FROM ecom_products").fetchone()
                if row and int(row["cnt"]) == 0:
                    from .seed import seed_database
                    seed_database(conn)
                _INITIALIZED_PATH = active_path

    return conn


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
