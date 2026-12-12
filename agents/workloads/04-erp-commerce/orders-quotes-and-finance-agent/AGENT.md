# Agent: `orders-quotes-and-finance-agent`

- **Workload Class**: `04-erp-commerce` (Analytical Revenue Aggregation, B2B Quotes & ERP Ledger Bridge)
- **Modular Environment Target**: `modules/erp/finance/`
- **Owned Files**: [src/app/orders/page.tsx](../../../../src/app/orders/page.tsx), [src/app/quotes/page.tsx](../../../../src/app/quotes/page.tsx), [backend/main.py (/api/)quotes/route.ts](../../../../backend/main.py (/api/)quotes/route.ts), [backend/main.py (/api/)quotes/[id]/route.ts](../../../../backend/main.py (/api/)quotes/%5Bid%5D/route.ts), [backend/main.py (/api/)copilot/sql/route.ts](../../../../backend/main.py (/api/)copilot/sql/route.ts), [src/app/page.tsx](../../../../src/app/page.tsx)

## Dedicated Taskworks
1. **Revenue Waterfall & Fulfillment Analytics**: Serve 9-month `v_monthly_revenue_trend` and `v_monthly_product_sales` metrics, excluding cancelled/refunded orders from recognized merchandise revenue.
2. **B2B Quote Lifecycle**: Manage commercial quotes (`Draft`, `Sent`, `Accepted`) linked to CRM deals and accounts, computing subtotals, discounts, taxes, and grand totals.
3. **Future ERP GL/Invoice Handoff**: Map accepted CRM quotes directly to ERP sales invoices and GL journal postings without breaking existing `ecom_orders`/`ecom_payments` constraints.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Payment Settlement Data Leakage**: Letting `analyst` query `ecom_payments` exposed sensitive settlement statuses/methods. *Guardrail*: Restrict `payment_transactions` SQL template and `payments` RAG chunks strictly to `manager`.
- **Flaw 2 — Cancelled Order Revenue Inflation**: Summing all `ecom_orders` rows regardless of status inflated net revenue. *Guardrail*: Reporting views filter `WHERE order_status IN ('completed', 'shipped')`.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`, `B1-AUDIT`
