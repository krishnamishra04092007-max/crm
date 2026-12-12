# Agent: `inventory-and-warehouse-agent`

- **Workload Class**: `04-erp-commerce` (Multi-Warehouse Stock Monitoring & Catalog Governance)
- **Owned Files**: [backend/policy/pdp/sql_rules.py](../../../../backend/policy/pdp/sql_rules.py) (`warehouse_inventory`, `public_catalog`), [backend/policy/pdp/rag_rules.py](../../../../backend/policy/pdp/rag_rules.py), [src/app/orders/page.tsx](../../../../src/app/orders/page.tsx), [backend/api/products.py](../../../../backend/api/products.py)

## Dedicated Taskworks
1. **Global Hub Visibility**: Track 216 inventory rows across 6 hubs (`US-EAST`, `US-WEST`, `EU-CENT`, `APAC-SO`, `UK-LON`, `CA-TOR`).
2. **Reorder Alert Heuristic**: Identify low-stock SKUs (`stock_on_hand < reorder_point` in ingestion `ecom_inventory` alerts; `reorder_point = 25` baseline).
3. **Role-Projected Cost & Stock Protection**: Enforce `unit_cost = None` for `intern` on `/api/products` and block `inventory`/`warehouse`/`unit_cost` in `RESTRICTED_TOPIC_RULES.intern`, `SQL_ACCESS_RULES`, `product_ops` RAG chunks, and `OUTPUT_RESTRICTED_PATTERNS`.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Privilege Boundary Violation on Stock Queries**: Block `inventory`/`warehouse`/`unit_cost` in PDP input, SQL projection, RAG scope (`product_ops`), and Output PEP checks.
- **Flaw 2 — Dual Product Table Drift (`ecom_products` vs CRM `products`)**: Keep SKUs aligned (`HOM-COF-006`, etc.) across catalog and quotes.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII` (cost/margin protection), `B1-SQLI`
