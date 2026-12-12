# Agent: `ecommerce-dataset-curator`

- **Workload Class**: `02-data-and-storage` (Deterministic Batch Seed & RAG Corpus Builder)
- **Owned Files**: [backend/db/seed.py](../../../../backend/db/seed.py), [backend/ingestion/loader.py](../../../../backend/ingestion/loader.py), [backend/ingestion/chunker.py](../../../../backend/ingestion/chunker.py), [backend/ingestion/pipeline.py](../../../../backend/ingestion/pipeline.py), [backend/api/dashboard.py](../../../../backend/api/dashboard.py)

## Dedicated Taskworks
1. **Structured E-Commerce Seeding**: SQLite DB stores 8 categories, 36 SKUs across 4 price tiers, 6 warehouses, 216 inventory rows, 8 promotions, 240 customers, 9 months (Apr–Dec 2026) of orders (`2,372` orders, `4,369` order items, `2,372` payments, `820` reviews), plus B2B CRM records.
2. **RBAC-Scoped RAG Corpus Indexing**: `backend/ingestion/` extracts and chunks 164 e-commerce/schema documents across all 8 `doc_type` scopes (`product`, `product_ops`, `promotions`, `monthly_sales`, `customer_segments`, `customer_pii`, `payments`, `schema`) and attaches `metadata["access"]` via `backend/policy/pep/ingestion.py`.
3. **Safe Re-Runs & Dry-Run Diffs**: `--dry-run` computes per-`doc_type` `add`/`change`/`remove`/`keep` counts without writing to SQLite; `--run` skips re-embedding unchanged `content_hash` rows and never deletes existing chunks.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Customer/Payment Scope Creep**: PDP `evaluate_ingestion_document` blocks any customer or payment source from targeting an `intern`-accessible `doc_type`.
- **Flaw 2 — CRM Tables Excluded**: Operational CRM tables (`deals`, `leads`, `contacts`, `accounts`, `activities`, `quotes`) are queried live with masking rather than ingested into `rag_chunks`.
- **Flaw 3 — Stale Chunk Retention**: Ingestion is non-deleting; removed source rows keep their old chunks in `rag_chunks` (reported under `remove` in `--dry-run`).

## Base-1 Security Controls Enforced
- `B1-PII`, `B1-RBAC` (synthetic non-real emails; separated `customer_pii` and `payments` RAG scopes)
