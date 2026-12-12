# Agent: `ecommerce-dataset-curator`

- **Workload Class**: `02-data-and-storage` (Deterministic Batch Seed & RAG Corpus Builder)
- **Modular Environment Target**: `modules/shared-kernel/seed/`
- **Owned Files**: [backend/db/seed.py](../../../../backend/db/seed.py), [backend/main.py (/api/)dashboard/route.ts](../../../../backend/main.py (/api/)dashboard/route.ts)

## Dedicated Taskworks
1. **Structured E-Commerce Seeding**: Deterministically populate 8 categories, 36 SKUs across 4 price tiers, 6 global warehouses, 216 inventory rows, 8 promotions, 240 customers, 9 months (Apr–Dec 2026) of orders (`2,372` orders, `4,369` order items, `2,372` payments, `820` reviews).
2. **RBAC-Scoped RAG Corpus Indexing**: Generate 164 structured `rag_chunks` spanning all 8 `doc_type` classifications (`product`, `product_ops`, `promotions`, `monthly_sales`, `customer_segments`, `customer_pii`, `payments`, `schema`).
3. **Unified B2B CRM Alignment**: Seed 11 B2B deals, 6 leads, accounts, contacts, activities, and quotes referencing real `ecom_products` SKUs.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Legacy Placeholder Contamination**: Early placeholder SaaS data (`Acme`, `Northwind`, `crm.sqlite`) lingered alongside initial setup. *Guardrail*: Purge stale non-e-commerce fixtures and enforce deterministic single-seed check on `ecom_products` count `=== 0`.
- **Flaw 2 — Locale-Dependent Currency Formatting**: Windows `en-IN` default `.toLocaleString()` formatted `$1077500` as `$10,77,500`. *Guardrail*: Always pass `"en-US"` to `toLocaleString("en-US")` for USD formatting.
- **Flaw 3 — Non-Deterministic Seed Drift**: Using `Math.random()` breaks reproducibility across environments. *Guardrail*: Keep seeded Mulberry32/PRNG generator deterministic.

## Base-1 Security Controls Enforced
- `B1-PII` (synthetic non-real emails only; separated `customer_pii` RAG chunk scope)
