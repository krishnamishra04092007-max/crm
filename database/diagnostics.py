"""Health and row-count diagnostics for the sole database/ecommerce_crm.sqlite."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.db.client import DATABASE_DIR, DB_PATH, get_connection  # noqa: E402


def get_database_diagnostics() -> dict:
    conn = get_connection()
    try:
        jm = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        tables = [
            "ecom_categories", "ecom_products", "ecom_warehouses", "ecom_inventory",
            "ecom_customers", "ecom_promotions", "ecom_orders", "ecom_order_items",
            "ecom_payments", "ecom_product_reviews", "audit_logs", "rag_chunks",
            "pipelines", "pipeline_stages", "accounts", "contacts", "leads",
            "deals", "activities", "products", "quotes", "quote_items",
        ]
        counts = {tbl: int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]) for tbl in tables}
        return {
            "databaseDir": str(DATABASE_DIR),
            "dbPath": str(DB_PATH),
            "journalMode": str(jm),
            "foreignKeys": int(fk),
            "tableCounts": counts,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    print(json.dumps(get_database_diagnostics(), indent=2))
