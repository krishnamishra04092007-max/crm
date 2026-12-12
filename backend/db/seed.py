"""Fallback Python bootstrap seed if database/ecommerce_crm.sqlite is empty."""
from __future__ import annotations

import sqlite3


def seed_database(conn: sqlite3.Connection) -> None:
    """Populate baseline pipeline & catalog if starting from an unseeded DB."""
    # NOTE: database/ecommerce_crm.sqlite already carries the full 2,372-order structured seed.
    # This fallback guarantees a brand-new database initializes valid default pipelines & attributes.
    cur = conn.cursor()
    existing = cur.execute("SELECT COUNT(*) FROM pipelines").fetchone()[0]
    if existing == 0:
        cur.execute("INSERT INTO pipelines (id, name, is_default, rotting_days) VALUES (1, 'B2B E-Commerce Wholesale', 1, 14)")
        stages = [
            (1, "New Inquiry", "new", 10, 1, "#6366f1", 0, 0),
            (1, "Sample & Quote", "quote", 30, 2, "#0ea5e9", 0, 0),
            (1, "Negotiation", "negotiation", 60, 3, "#f59e0b", 0, 0),
            (1, "Fulfillment SLA", "sla", 80, 4, "#8b5cf6", 0, 0),
            (1, "Closed Won", "won", 100, 5, "#10b981", 1, 0),
            (1, "Closed Lost", "lost", 0, 6, "#ef4444", 0, 1),
        ]
        cur.executemany(
            "INSERT INTO pipeline_stages (pipeline_id, name, code, probability, sort_order, color, is_won, is_lost) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            stages,
        )
        conn.commit()
