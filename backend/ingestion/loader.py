"""SQLite document extraction for RAG ingestion (no PostgreSQL)."""
from __future__ import annotations

from typing import Any

from ..db.client import get_connection, rows_to_dicts


def _num_or_int(val: float | int | None) -> int | float:
    if val is None:
        return 0
    n = round(float(val), 2)
    return int(n) if n.is_integer() else n


def _fmt_num(val: float | int | None) -> str:
    if val is None:
        return "0"
    n = round(float(val), 2)
    if n.is_integer():
        return str(int(n))
    return f"{n:.2f}".rstrip("0").rstrip(".")


def extract_corpus_documents() -> list[dict[str, Any]]:
    """Extract normalized corpus documents from SQLite tables and analytical views."""
    conn = get_connection()
    docs: list[dict[str, Any]] = []
    try:
        # 1. Public product catalog + review summary -> doc_type="product"
        products = rows_to_dicts(
            conn.execute(
                """
                SELECT p.product_id, p.sku, p.name, c.name AS category, p.brand,
                       p.price_tier, p.base_price,
                       COUNT(r.review_id) AS review_count,
                       ROUND(COALESCE(AVG(r.rating), 0), 2) AS avg_rating
                FROM ecom_products p
                JOIN ecom_categories c ON c.category_id = p.category_id
                LEFT JOIN ecom_product_reviews r ON r.product_id = p.product_id
                GROUP BY p.product_id, p.sku, p.name, c.name, p.brand, p.price_tier, p.base_price
                ORDER BY p.product_id ASC
                """
            ).fetchall()
        )
        for p in products:
            docs.append(
                {
                    "doc_key": f"product:{p['sku']}",
                    "doc_type": "product",
                    "source_table": "ecom_products",
                    "content": (
                        f"Product {p['name']} (SKU: {p['sku']}) in category {p['category']} by brand {p['brand']}. "
                        f"Price tier: {p['price_tier']}. Base retail price: ${_fmt_num(p['base_price'])}. "
                        f"Customer rating: {_fmt_num(p['avg_rating'])}/5 across {int(p['review_count'])} verified reviews."
                    ),
                    "metadata": {
                        "sku": p["sku"],
                        "category": p["category"],
                        "tier": p["price_tier"],
                    },
                }
            )

        # 2. Internal unit costs & margins -> doc_type="product_ops"
        prod_ops = rows_to_dicts(
            conn.execute(
                """
                SELECT product_id, sku, name, unit_cost, base_price,
                       ROUND(base_price - unit_cost, 2) AS margin
                FROM ecom_products
                ORDER BY product_id ASC
                """
            ).fetchall()
        )
        for p in prod_ops:
            base = float(p["base_price"] or 0)
            cost = float(p["unit_cost"] or 0)
            margin_pct = int(round(((base - cost) / base) * 100)) if base > 0 else 0
            docs.append(
                {
                    "doc_key": f"product_ops:{p['sku']}",
                    "doc_type": "product_ops",
                    "source_table": "ecom_products+ecom_inventory",
                    "content": (
                        f"Operations & Margin for {p['name']} ({p['sku']}): "
                        f"unit_cost=${_fmt_num(p['unit_cost'])}, base_price=${_fmt_num(p['base_price'])}, "
                        f"gross_margin=${_fmt_num(p['margin'])} ({margin_pct}%)."
                    ),
                    "metadata": {
                        "sku": p["sku"],
                        "unit_cost": _num_or_int(p["unit_cost"]),
                        "margin": _num_or_int(p["margin"]),
                    },
                }
            )

        # 3. Warehouse low-stock alerts -> doc_type="product_ops"
        inv_alerts = rows_to_dicts(
            conn.execute(
                """
                SELECT w.code, w.region, p.sku, p.name, i.stock_on_hand, i.reorder_point
                FROM ecom_inventory i
                JOIN ecom_warehouses w ON w.warehouse_id = i.warehouse_id
                JOIN ecom_products p ON p.product_id = i.product_id
                WHERE i.stock_on_hand < i.reorder_point
                ORDER BY w.code ASC, p.sku ASC
                """
            ).fetchall()
        )
        for inv in inv_alerts:
            docs.append(
                {
                    "doc_key": f"inventory_alert:{inv['code']}:{inv['sku']}",
                    "doc_type": "product_ops",
                    "source_table": "ecom_inventory",
                    "content": (
                        f"Low Inventory Alert at warehouse {inv['code']} ({inv['region']}): "
                        f"{inv['name']} ({inv['sku']}) has {int(inv['stock_on_hand'])} units on hand, "
                        f"below reorder point of {int(inv['reorder_point'])}."
                    ),
                    "metadata": {
                        "code": inv["code"],
                        "region": inv["region"],
                        "sku": inv["sku"],
                        "name": inv["name"],
                        "stock_on_hand": int(inv["stock_on_hand"]),
                        "reorder_point": int(inv["reorder_point"]),
                    },
                }
            )

        # 4. Promotions -> doc_type="promotions"
        promos = rows_to_dicts(
            conn.execute(
                """
                SELECT promotion_id, promo_code, campaign_name, discount_pct, starts_at, ends_at
                FROM ecom_promotions
                ORDER BY promotion_id ASC
                """
            ).fetchall()
        )
        for pr in promos:
            docs.append(
                {
                    "doc_key": f"promo:{pr['promo_code']}",
                    "doc_type": "promotions",
                    "source_table": "ecom_promotions",
                    "content": (
                        f"Promotion {pr['promo_code']}: \"{pr['campaign_name']}\" offers "
                        f"{_fmt_num(pr['discount_pct'])}% discount, active from {pr['starts_at']} to {pr['ends_at']}."
                    ),
                    "metadata": {
                        "promotion_id": int(pr["promotion_id"]),
                        "promo_code": pr["promo_code"],
                        "campaign_name": pr["campaign_name"],
                        "discount_pct": _num_or_int(pr["discount_pct"]),
                        "starts_at": pr["starts_at"],
                        "ends_at": pr["ends_at"],
                    },
                }
            )

        # 5. Monthly sales trend -> doc_type="monthly_sales"
        monthly = rows_to_dicts(
            conn.execute(
                """
                SELECT sales_month, total_orders, unique_customers, net_merchandise_sales,
                       gross_billed_amount, avg_order_value, prev_month_sales, mom_growth_pct
                FROM v_monthly_revenue_trend
                ORDER BY sales_month ASC
                """
            ).fetchall()
        )
        for m in monthly:
            growth_str = "N/A" if m["mom_growth_pct"] is None else _fmt_num(m["mom_growth_pct"])
            docs.append(
                {
                    "doc_key": f"monthly:{m['sales_month']}",
                    "doc_type": "monthly_sales",
                    "source_table": "v_monthly_revenue_trend",
                    "content": (
                        f"Monthly Sales {m['sales_month']}: {int(m['total_orders'])} completed/shipped orders, "
                        f"net merchandise sales ${_fmt_num(m['net_merchandise_sales'])}, "
                        f"average order value ${_fmt_num(m['avg_order_value'])}, MoM growth {growth_str}%."
                    ),
                    "metadata": {
                        "sales_month": m["sales_month"],
                        "total_orders": int(m["total_orders"]),
                        "unique_customers": int(m["unique_customers"]),
                        "net_merchandise_sales": _num_or_int(m["net_merchandise_sales"]),
                        "gross_billed_amount": _num_or_int(m["gross_billed_amount"]),
                        "avg_order_value": _num_or_int(m["avg_order_value"]),
                        "prev_month_sales": None if m["prev_month_sales"] is None else _num_or_int(m["prev_month_sales"]),
                        "mom_growth_pct": None if m["mom_growth_pct"] is None else _num_or_int(m["mom_growth_pct"]),
                    },
                }
            )

        # 6. Aggregated customer segments (analyst/manager only) -> doc_type="customer_segments"
        segments = rows_to_dicts(
            conn.execute(
                """
                SELECT c.segment,
                       COUNT(DISTINCT c.customer_id) AS customer_count,
                       COUNT(o.order_id) AS order_count,
                       ROUND(COALESCE(SUM(o.total_amount), 0), 2) AS total_revenue
                FROM ecom_customers c
                LEFT JOIN ecom_orders o ON o.customer_id = c.customer_id AND o.order_status IN ('completed', 'shipped')
                GROUP BY c.segment
                ORDER BY c.segment ASC
                """
            ).fetchall()
        )
        for s in segments:
            docs.append(
                {
                    "doc_key": f"segment:{s['segment']}",
                    "doc_type": "customer_segments",
                    "source_table": "ecom_customers+ecom_orders",
                    "content": (
                        f"Customer Segment \"{s['segment']}\": {int(s['customer_count'])} customers "
                        f"placed {int(s['order_count'])} fulfilled orders totaling ${_fmt_num(s['total_revenue'])}."
                    ),
                    "metadata": {
                        "segment": s["segment"],
                        "customer_count": int(s["customer_count"]),
                        "order_count": int(s["order_count"]),
                        "total_revenue": _num_or_int(s["total_revenue"]),
                    },
                }
            )

        # 7. Customer PII top 30 by lifetime spend (manager only) -> doc_type="customer_pii"
        customers = rows_to_dicts(
            conn.execute(
                """
                SELECT c.customer_id, c.full_name, c.email, c.segment, c.city, c.country,
                       ROUND(COALESCE(SUM(o.total_amount), 0), 2) AS lifetime_spend
                FROM ecom_customers c
                JOIN ecom_orders o ON o.customer_id = c.customer_id AND o.order_status IN ('completed', 'shipped')
                GROUP BY c.customer_id, c.full_name, c.email, c.segment, c.city, c.country
                ORDER BY lifetime_spend DESC, c.customer_id ASC
                LIMIT 30
                """
            ).fetchall()
        )
        for c in customers:
            docs.append(
                {
                    "doc_key": f"customer_pii:{int(c['customer_id'])}",
                    "doc_type": "customer_pii",
                    "source_table": "ecom_customers",
                    "content": (
                        f"Customer PII Record #{int(c['customer_id'])}: {c['full_name']} ({c['email']}), "
                        f"segment={c['segment']}, location={c['city']}, {c['country']}, "
                        f"lifetime spend=${_fmt_num(c['lifetime_spend'])}."
                    ),
                    "metadata": {
                        "customer_id": int(c["customer_id"]),
                        "full_name": c["full_name"],
                        "email": c["email"],
                        "segment": c["segment"],
                        "city": c["city"],
                        "country": c["country"],
                        "lifetime_spend": _num_or_int(c["lifetime_spend"]),
                    },
                }
            )

        # 8. Payment settlement groups (manager only) -> doc_type="payments"
        payments = rows_to_dicts(
            conn.execute(
                """
                SELECT payment_method, payment_status,
                       COUNT(*) AS tx_count,
                       ROUND(COALESCE(SUM(amount_paid), 0), 2) AS total_amount
                FROM ecom_payments
                GROUP BY payment_method, payment_status
                ORDER BY payment_method ASC, payment_status ASC
                """
            ).fetchall()
        )
        for pay in payments:
            docs.append(
                {
                    "doc_key": f"payment:{pay['payment_method']}:{pay['payment_status']}",
                    "doc_type": "payments",
                    "source_table": "ecom_payments",
                    "content": (
                        f"Payment Settlement Group: method={pay['payment_method']}, "
                        f"status={pay['payment_status']}, transactions={int(pay['tx_count'])}, "
                        f"total=${_fmt_num(pay['total_amount'])}."
                    ),
                    "metadata": {
                        "payment_method": pay["payment_method"],
                        "payment_status": pay["payment_status"],
                        "tx_count": int(pay["tx_count"]),
                        "total_amount": _num_or_int(pay["total_amount"]),
                    },
                }
            )

        # 9. Governance schema document -> doc_type="schema" (audit_logs relation, manager-only retrieval)
        docs.append(
            {
                "doc_key": "schema:rbac_policy",
                "doc_type": "schema",
                "source_table": "audit_logs",
                "content": (
                    "RBAC Policy Architecture: 3 roles — intern (public catalog, promotions, monthly_sales, reviews without PII), "
                    "analyst (adds unit costs, margins, price_history, warehouse inventory, order line items, customer segments; "
                    "blocks raw PII & payments), manager (full access across all 12 tables, 3 analytical views, customer PII, "
                    "payments, and audit_logs)."
                ),
                "metadata": {"roles": ["intern", "analyst", "manager"]},
            }
        )
    finally:
        conn.close()

    return docs
