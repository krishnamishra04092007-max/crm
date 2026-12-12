# Sole Project Database (`database/`)

This directory is the **single, authoritative database home** for the CRM + E-Commerce + RBAC + RAG platform.

## Directory Contents

| Artifact | Purpose |
| :--- | :--- |
| `ecommerce_crm.sqlite` | Active Node `node:sqlite` (`DatabaseSync`) SQLite database running in `WAL` mode with `foreign_keys = ON`. |
| `schema.sql` | Canonical DDL specification synchronized with `backend/db/client.py`. |
| `index.ts` | Single diagnostic & re-export entry module (`getDb`, `DB_PATH`, `DATABASE_DIR`, `getDatabaseDiagnostics`). |

## Logical Domain Partitioning (24 Tables + 3 Views)

1. **E-Commerce / ERP Core (`11` tables)**: `ecom_categories`, `ecom_products`, `ecom_price_history`, `ecom_warehouses`, `ecom_inventory`, `ecom_customers`, `ecom_promotions`, `ecom_orders`, `ecom_order_items`, `ecom_payments`, `ecom_product_reviews`.
2. **Governance & Grounded RAG (`2` tables)**: `audit_logs`, `rag_chunks`.
3. **RBAC-Projected Analytical Views (`3` views)**: `v_sales_summary`, `v_monthly_product_sales`, `v_monthly_revenue_trend`.
4. **CRM Pipeline Domain (`11` tables)**: `pipelines`, `pipeline_stages`, `accounts`, `contacts`, `leads`, `deals`, `activities`, `products`, `quotes`, `quote_items`, `custom_attributes`.

## Base-1 Database Security Controls

- **Single Connection Factory**: Every API route, repository (`backend/crm/repositories.py`), and PEP engine (`backend/security/pep.py`) acquires its handle solely via `getDb()`.
- **No Raw Ad-Hoc SQL Exposure**: User queries are matched to allowlisted templates (`SQL_TEMPLATES`) and column-projected per RBAC role (`buildProjectedSql`) in `backend/security/pdp.py`.
- **Parameterized Queries**: All CRM mutations bind user input using SQLite `?` parameters.
- **Role-Based PII & Financial Masking**: `intern` and `analyst` cannot query `ecom_customers` PII, `ecom_payments`, or `audit_logs`; CRM repositories mask `email` and `phone` and redact `unit_cost` for `intern`.
- **Immutable Audit Trail**: Every auth decision, SQL template run, and Copilot RAG request inserts an append-only row into `audit_logs`.

## Future Two-Repo Fusion (CRM + ERP) Readiness

Upcoming fusion of the branded CRM template repository and the ERP template repository will extend this sole database cleanly by attaching modular table prefixes (`erp_suppliers`, `erp_purchase_orders`, `erp_grn_receipts`, `erp_gl_entries`, `crm_brand_tenants`) using foreign keys anchored to `ecom_products(product_id)`, `ecom_warehouses(warehouse_id)`, `accounts(id)`, and `quotes(id)`.
