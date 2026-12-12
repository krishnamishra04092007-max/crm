# Sole Project Database (`database/`)

This directory is the **single authoritative database home** (`database/ecommerce_crm.sqlite`) for the CRM + E-Commerce + RBAC + RAG platform. Legacy files under `data/` are unused at runtime and untracked in Git.

## Directory Contents

| Artifact | Purpose |
| :--- | :--- |
| `ecommerce_crm.sqlite` | Active SQLite database running in `WAL` mode with `foreign_keys = ON`. |
| `schema.sql` | Canonical DDL specification synchronized with `backend/db/client.py`. |
| `diagnostics.py` | Python CLI diagnostics script inspecting journal mode, foreign keys, and table counts. |

## Logical Domain Partitioning (24 Tables + 3 Views)

1. **E-Commerce / ERP Core (`11` tables)**: `ecom_categories`, `ecom_products`, `ecom_price_history`, `ecom_warehouses`, `ecom_inventory`, `ecom_customers`, `ecom_promotions`, `ecom_orders`, `ecom_order_items`, `ecom_payments`, `ecom_product_reviews`.
2. **Governance & Grounded RAG (`2` tables)**: `audit_logs`, `rag_chunks`.
3. **RBAC-Projected Analytical Views (`3` views)**: `v_sales_summary`, `v_monthly_product_sales`, `v_monthly_revenue_trend`.
4. **CRM Pipeline Domain (`11` tables)**: `pipelines`, `pipeline_stages`, `accounts`, `contacts`, `leads`, `deals`, `activities`, `products`, `quotes`, `quote_items`, `custom_attributes`.

## Database Security Controls

- **Single Connection Factory**: Every API route, repository (`backend/crm/repositories.py`), ingestion loader (`backend/ingestion/loader.py`), and retrieval helper acquires its connection via `get_connection()` in `backend/db/client.py` (supporting `CRM_DB_PATH` isolation in tests).
- **No Raw Ad-Hoc SQL Exposure**: Copilot SQL queries are matched to allowlisted template IDs (`SQL_ACCESS_RULES` in `backend/policy/pdp/sql_rules.py` as the sole column source of truth, paired with column expressions in `backend/query/context.py`) and built via `build_projected_sql`.
- **Parameterized Queries**: All CRM mutations bind user input using SQLite `?` parameters.
- **Role-Based PII & Financial Masking**: `intern` and `analyst` cannot query `ecom_customers` PII, `ecom_payments`, or `audit_logs`; CRM repositories mask `email`, `phone`, and PII embedded in activity `subject`/`description` per role, and redact `unit_cost` and `quotes` for `intern`.
- **Immutable Audit Trail**: Auth checks, SQL template runs, ingestion runs, Output PEP blocks, and `403` probes insert append-only rows into `audit_logs`.
