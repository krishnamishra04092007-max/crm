# Agent: `inventory-and-warehouse-agent`

- **Workload Class**: `04-erp-commerce` (Multi-Warehouse Stock Monitoring & Future ERP Supply Bridge)
- **Modular Environment Target**: `modules/erp/inventory/`
- **Owned Files**: [backend/security/pdp.py](../../../../backend/security/pdp.py) (`inventory_levels`, `public_catalog`), [src/app/orders/page.tsx](../../../../src/app/orders/page.tsx), [backend/main.py (/api/)products/route.ts](../../../../backend/main.py (/api/)products/route.ts)

## Dedicated Taskworks
1. **Global Hub Visibility**: Track 216 inventory rows across 6 hubs (`US-EAST`, `US-WEST`, `EU-CENT`, `APAC-SO`, `UK-LON`, `CA-TOR`).
2. **Reorder Alert Heuristic**: Identify low-stock SKUs where `stock_on_hand <= reorder_point` (`reorder_point = 25` baseline).
3. **ERP Repository Fusion Bridge**: Expose stable `sku` + `warehouse_code` contracts so incoming ERP purchase orders (`PO`) and goods receipt notes (`GRN`) increment `ecom_inventory.stock_on_hand` atomically.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Privilege Boundary Violation on Stock Queries**: Exposing `ecom_inventory` or `unit_cost` to `intern` leaked supplier/operations posture. *Guardrail*: Block `inventory`/`warehouse`/`unit_cost` in `RESTRICTED_TOPIC_RULES.intern` and redact `unit_cost` in `/api/products`.
- **Flaw 2 — Dual Product Table Drift (`ecom_products` vs CRM `products`)**: Quotes reference CRM `products` while e-commerce orders reference `ecom_products`. *Guardrail*: Keep SKUs aligned (`HOM-COF-006`, etc.) and unify via shared SKU master view during ERP fusion.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII` (cost/margin protection), `B1-SQLI`
