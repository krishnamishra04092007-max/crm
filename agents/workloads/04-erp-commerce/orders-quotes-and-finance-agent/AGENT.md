# Agent: `orders-quotes-and-finance-agent`

- **Workload Class**: `04-erp-commerce` (Analytical Revenue Aggregation & B2B Quotes)
- **Owned Files**: [src/app/orders/page.tsx](../../../../src/app/orders/page.tsx), [src/app/quotes/page.tsx](../../../../src/app/quotes/page.tsx), [backend/api/quotes.py](../../../../backend/api/quotes.py), [backend/api/copilot.py](../../../../backend/api/copilot.py), [src/app/page.tsx](../../../../src/app/page.tsx)

## Dedicated Taskworks
1. **Revenue Waterfall & Fulfillment Analytics**: Serve 9-month `v_monthly_revenue_trend` and `v_monthly_product_sales` metrics (`completed` and `shipped` orders only).
2. **B2B Quote Lifecycle & RBAC**: Manage commercial quotes (`Draft`, `Sent`, `Accepted`) restricted by PDP (`GET`/`POST`/`PATCH` require `analyst` or `manager`; `intern` receives `403` on `/api/quotes` and an empty `quotes` list on `/api/deals/{id}`; `DELETE` requires `manager`).
3. **Order Date Projection Override**: In `orders_line_items`, `analyst` receives truncated 10-character `substr(o.order_date, 1, 10)` while `manager` receives full timestamps, driven by PDP `sql_rules.py` + `context.py`.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Payment Settlement Data Leakage**: Restrict `payment_transactions` SQL template, `ecom_payments`, and `payments` RAG chunks strictly to `manager` across PDP, ingestion PEP, and Output PEP.
- **Flaw 2 — Cancelled Order Revenue Inflation**: Reporting views filter `WHERE order_status IN ('completed', 'shipped')`.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`, `B1-AUDIT`
