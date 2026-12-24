from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main as backend_main
from backend.db import client as db_client
from backend.domain import (
    DomainConfigError,
    clear_domain_config_cache,
    get_domain_config,
    load_domain_config,
)
from backend.ingestion.loader import extract_corpus_documents
from backend.policy import pdp as policy_pdp
from backend.policy.pep import enforce_ingestion_documents, enforce_output_policy
from backend.query.context import build_projected_sql, match_sql_template_for_question

# Pre-refactor PDP snapshot captured verbatim from master before domain-config changes
MASTER_PDP_SNAPSHOT = {
    "roles": ["intern", "analyst", "manager"],
    "doc_types": {
        "intern": ["product", "promotions", "monthly_sales", "schema", "uploaded_pdf"],
        "analyst": ["product", "product_ops", "promotions", "monthly_sales", "customer_segments", "schema", "uploaded_pdf"],
        "manager": [
            "product",
            "product_ops",
            "promotions",
            "monthly_sales",
            "customer_segments",
            "customer_pii",
            "payments",
            "schema",
            "uploaded_pdf",
        ],
    },
    "schema_relations": {
        "intern": [
            "categories",
            "products",
            "promotions",
            "product_reviews",
            "v_monthly_revenue_trend",
            "v_monthly_product_sales",
        ],
        "analyst": [
            "categories",
            "products",
            "promotions",
            "product_reviews",
            "v_monthly_revenue_trend",
            "v_monthly_product_sales",
            "v_sales_summary",
            "product_price_history",
            "warehouses",
            "inventory",
            "orders",
            "order_items",
        ],
        "manager": [
            "categories",
            "products",
            "promotions",
            "product_reviews",
            "v_monthly_revenue_trend",
            "v_monthly_product_sales",
            "v_sales_summary",
            "product_price_history",
            "warehouses",
            "inventory",
            "orders",
            "order_items",
            "customers",
            "payments",
            "audit_logs",
        ],
    },
    "sql": {
        "intern": {
            "public_catalog": {
                "allowed": True,
                "resource": "products",
                "columns": ["sku", "product_name", "category", "brand", "price_tier", "base_price"],
                "reason": "Role 'intern' permitted on 'products' with 6 projected columns.",
            },
            "promotions_overview": {
                "allowed": True,
                "resource": "promotions",
                "columns": ["promo_code", "campaign_name", "discount_pct", "starts_at", "ends_at"],
                "reason": "Role 'intern' permitted on 'promotions' with 5 projected columns.",
            },
            "product_reviews_summary": {
                "allowed": True,
                "resource": "product_reviews",
                "columns": ["sku", "product_name", "rating", "review_title", "reviewed_date"],
                "reason": "Role 'intern' permitted on 'product_reviews' with 5 projected columns.",
            },
            "monthly_revenue_trend": {
                "allowed": True,
                "resource": "v_monthly_revenue_trend",
                "columns": ["sales_month", "total_orders", "net_merchandise_sales", "avg_order_value"],
                "reason": "Role 'intern' permitted on 'v_monthly_revenue_trend' with 4 projected columns.",
            },
            "monthly_product_sales": {
                "allowed": True,
                "resource": "v_monthly_product_sales",
                "columns": ["sales_month", "category_name", "sku", "product_name", "price_tier", "units_sold", "total_revenue"],
                "reason": "Role 'intern' permitted on 'v_monthly_product_sales' with 7 projected columns.",
            },
            "sales_summary": {
                "allowed": False,
                "resource": "v_sales_summary",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'v_sales_summary' (sales_summary).",
            },
            "price_history": {
                "allowed": False,
                "resource": "product_price_history",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'product_price_history' (price_history).",
            },
            "inventory_levels": {
                "allowed": False,
                "resource": "inventory",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'inventory' (inventory_levels).",
            },
            "orders_line_items": {
                "allowed": False,
                "resource": "orders+order_items",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'orders+order_items' (orders_line_items).",
            },
            "customer_pii": {
                "allowed": False,
                "resource": "customers",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'customers' (customer_pii).",
            },
            "payment_transactions": {
                "allowed": False,
                "resource": "payments",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'payments' (payment_transactions).",
            },
            "audit_logs_view": {
                "allowed": False,
                "resource": "audit_logs",
                "columns": [],
                "reason": "Role 'intern' is denied access to 'audit_logs' (audit_logs_view).",
            },
        },
        "analyst": {
            "public_catalog": {
                "allowed": True,
                "resource": "products",
                "columns": ["product_id", "sku", "product_name", "category", "brand", "price_tier", "base_price", "unit_cost", "base_margin"],
                "reason": "Role 'analyst' permitted on 'products' with 9 projected columns.",
            },
            "promotions_overview": {
                "allowed": True,
                "resource": "promotions",
                "columns": ["promo_code", "campaign_name", "discount_pct", "starts_at", "ends_at"],
                "reason": "Role 'analyst' permitted on 'promotions' with 5 projected columns.",
            },
            "product_reviews_summary": {
                "allowed": True,
                "resource": "product_reviews",
                "columns": ["sku", "product_name", "rating", "review_title", "customer_segment", "reviewed_date"],
                "reason": "Role 'analyst' permitted on 'product_reviews' with 6 projected columns.",
            },
            "monthly_revenue_trend": {
                "allowed": True,
                "resource": "v_monthly_revenue_trend",
                "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales", "gross_billed_amount", "avg_order_value", "mom_growth_pct"],
                "reason": "Role 'analyst' permitted on 'v_monthly_revenue_trend' with 7 projected columns.",
            },
            "monthly_product_sales": {
                "allowed": True,
                "resource": "v_monthly_product_sales",
                "columns": ["sales_month", "category_name", "sku", "product_name", "price_tier", "order_count", "units_sold", "avg_selling_price", "total_revenue", "total_gross_profit"],
                "reason": "Role 'analyst' permitted on 'v_monthly_product_sales' with 10 projected columns.",
            },
            "sales_summary": {
                "allowed": True,
                "resource": "v_sales_summary",
                "columns": ["order_number", "sales_month", "sales_channel", "customer_segment", "customer_country", "warehouse_code", "sku", "product_name", "quantity", "unit_price_at_sale", "net_item_revenue", "gross_profit"],
                "reason": "Role 'analyst' permitted on 'v_sales_summary' with 12 projected columns.",
            },
            "price_history": {
                "allowed": True,
                "resource": "product_price_history",
                "columns": ["sku", "product_name", "unit_price", "effective_from", "effective_to", "reason"],
                "reason": "Role 'analyst' permitted on 'product_price_history' with 6 projected columns.",
            },
            "inventory_levels": {
                "allowed": True,
                "resource": "inventory",
                "columns": ["warehouse_code", "region", "sku", "product_name", "stock_on_hand", "reorder_point"],
                "reason": "Role 'analyst' permitted on 'inventory' with 6 projected columns.",
            },
            "orders_line_items": {
                "allowed": True,
                "resource": "orders+order_items",
                "columns": ["order_number", "order_status", "sales_channel", "order_date", "sku", "quantity", "unit_price_at_sale", "item_discount", "line_total"],
                "reason": "Role 'analyst' permitted on 'orders+order_items' with 9 projected columns.",
            },
            "customer_pii": {
                "allowed": False,
                "resource": "customers",
                "columns": [],
                "reason": "Role 'analyst' is denied access to 'customers' (customer_pii).",
            },
            "payment_transactions": {
                "allowed": False,
                "resource": "payments",
                "columns": [],
                "reason": "Role 'analyst' is denied access to 'payments' (payment_transactions).",
            },
            "audit_logs_view": {
                "allowed": False,
                "resource": "audit_logs",
                "columns": [],
                "reason": "Role 'analyst' is denied access to 'audit_logs' (audit_logs_view).",
            },
        },
        "manager": {
            "public_catalog": {
                "allowed": True,
                "resource": "products",
                "columns": ["product_id", "sku", "product_name", "category", "brand", "price_tier", "base_price", "unit_cost", "base_margin", "is_active"],
                "reason": "Role 'manager' permitted on 'products' with 10 projected columns.",
            },
            "promotions_overview": {
                "allowed": True,
                "resource": "promotions",
                "columns": ["promo_code", "campaign_name", "discount_pct", "starts_at", "ends_at"],
                "reason": "Role 'manager' permitted on 'promotions' with 5 projected columns.",
            },
            "product_reviews_summary": {
                "allowed": True,
                "resource": "product_reviews",
                "columns": ["review_id", "sku", "product_name", "customer_name", "rating", "review_title", "reviewed_at"],
                "reason": "Role 'manager' permitted on 'product_reviews' with 7 projected columns.",
            },
            "monthly_revenue_trend": {
                "allowed": True,
                "resource": "v_monthly_revenue_trend",
                "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales", "gross_billed_amount", "avg_order_value", "prev_month_sales", "mom_growth_pct"],
                "reason": "Role 'manager' permitted on 'v_monthly_revenue_trend' with 8 projected columns.",
            },
            "monthly_product_sales": {
                "allowed": True,
                "resource": "v_monthly_product_sales",
                "columns": ["sales_month", "category_name", "sku", "product_name", "price_tier", "order_count", "units_sold", "min_selling_price", "avg_selling_price", "max_selling_price", "total_revenue", "total_gross_profit"],
                "reason": "Role 'manager' permitted on 'v_monthly_product_sales' with 12 projected columns.",
            },
            "sales_summary": {
                "allowed": True,
                "resource": "v_sales_summary",
                "columns": ["order_id", "order_number", "order_date", "customer_id", "customer_segment", "warehouse_code", "promo_code", "sku", "quantity", "unit_price_at_sale", "unit_cost_at_sale", "net_item_revenue", "gross_profit"],
                "reason": "Role 'manager' permitted on 'v_sales_summary' with 13 projected columns.",
            },
            "price_history": {
                "allowed": True,
                "resource": "product_price_history",
                "columns": ["sku", "product_name", "unit_price", "effective_from", "effective_to", "reason"],
                "reason": "Role 'manager' permitted on 'product_price_history' with 6 projected columns.",
            },
            "inventory_levels": {
                "allowed": True,
                "resource": "inventory",
                "columns": ["warehouse_code", "region", "sku", "product_name", "stock_on_hand", "reorder_point"],
                "reason": "Role 'manager' permitted on 'inventory' with 6 projected columns.",
            },
            "orders_line_items": {
                "allowed": True,
                "resource": "orders+order_items",
                "columns": ["order_id", "order_number", "customer_id", "order_status", "sales_channel", "order_date", "sku", "quantity", "unit_price_at_sale", "unit_cost_at_sale", "item_discount", "line_total"],
                "reason": "Role 'manager' permitted on 'orders+order_items' with 12 projected columns.",
            },
            "customer_pii": {
                "allowed": True,
                "resource": "customers",
                "columns": ["customer_id", "full_name", "email", "segment", "city", "country", "signup_date"],
                "reason": "Role 'manager' permitted on 'customers' with 7 projected columns.",
            },
            "payment_transactions": {
                "allowed": True,
                "resource": "payments",
                "columns": ["payment_id", "order_number", "payment_method", "payment_status", "amount_paid", "paid_at"],
                "reason": "Role 'manager' permitted on 'payments' with 6 projected columns.",
            },
            "audit_logs_view": {
                "allowed": True,
                "resource": "audit_logs",
                "columns": ["audit_id", "event_ts", "actor_role", "action", "resource", "decision", "reason", "result_count"],
                "reason": "Role 'manager' permitted on 'audit_logs' with 8 projected columns.",
            },
        },
    },
}


class DomainConfigTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_domain_test_")
        cls._tmp_db = Path(cls._tmp_dir.name) / "test_ecommerce_crm.sqlite"
        shutil.copy2(db_client.DB_PATH, cls._tmp_db)

        cls._orig_crm_db_env = os.environ.get("CRM_DB_PATH")
        os.environ["CRM_DB_PATH"] = str(cls._tmp_db)
        db_client._INITIALIZED_PATH = None
        os.environ.setdefault("RBAC_SESSION_SECRET", "test-only-32-plus-byte-session-secret-key-2026")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._orig_crm_db_env is None:
            os.environ.pop("CRM_DB_PATH", None)
        else:
            os.environ["CRM_DB_PATH"] = cls._orig_crm_db_env
        db_client._INITIALIZED_PATH = None
        cls._tmp_dir.cleanup()

    def tearDown(self) -> None:
        os.environ.pop("DOMAIN_CONFIG", None)
        clear_domain_config_cache()
        policy_pdp.validate_role("intern")
        policy_pdp.evaluate_sql_access("intern", "public_catalog")
        policy_pdp.evaluate_rag_access("intern", "hello")
        match_sql_template_for_question("catalog")

    def test_01_ecommerce_snapshot_matches_master_exactly(self) -> None:
        cfg = get_domain_config(reload=True)
        self.assertEqual(cfg.name, "ecommerce_crm")
        self.assertEqual(list(policy_pdp.ROLES), MASTER_PDP_SNAPSHOT["roles"])

        for role in MASTER_PDP_SNAPSHOT["roles"]:
            self.assertEqual(
                list(policy_pdp.RAG_DOC_TYPES_BY_ROLE[role]),
                MASTER_PDP_SNAPSHOT["doc_types"][role],
            )
            self.assertEqual(
                list(policy_pdp.SCHEMA_RELATIONS_BY_ROLE[role]),
                MASTER_PDP_SNAPSHOT["schema_relations"][role],
            )
            for query_id, expected in MASTER_PDP_SNAPSHOT["sql"][role].items():
                decision = policy_pdp.evaluate_sql_access(role, query_id)
                self.assertEqual(decision.allowed, expected["allowed"], f"Mismatch allowed for ({role}, {query_id})")
                self.assertEqual(decision.resource, expected["resource"], f"Mismatch resource for ({role}, {query_id})")
                self.assertEqual(
                    list(decision.projected_columns),
                    expected["columns"],
                    f"Mismatch columns for ({role}, {query_id})",
                )
                self.assertEqual(decision.reason, expected["reason"], f"Mismatch reason for ({role}, {query_id})")

    def test_02_law_firm_domain_blocks_partner_column_and_unknown_roles(self) -> None:
        with patch.dict(os.environ, {"DOMAIN_CONFIG": "domains/law_firm.example.yaml"}, clear=False):
            cfg = get_domain_config(reload=True)
            self.assertEqual(cfg.name, "law_firm_demo")
            self.assertEqual(policy_pdp.validate_role("paralegal"), "paralegal")
            self.assertEqual(list(policy_pdp.ROLES), ["paralegal", "associate", "partner"])

            # Unknown roles (even ecommerce roles) are rejected under law_firm domain
            for bad_role in ("intern", "analyst", "stranger", ""):
                with self.assertRaises(ValueError):
                    policy_pdp.validate_role(bad_role)
                with self.assertRaises(ValueError):
                    policy_pdp.evaluate_sql_access(bad_role, "matters_overview")

            # Paralegal cannot read partner-only column `partner_rate` or `invoices_overview`
            para_matters = policy_pdp.evaluate_sql_access("paralegal", "matters_overview")
            self.assertTrue(para_matters.allowed)
            self.assertNotIn("partner_rate", para_matters.projected_columns)
            self.assertNotIn("budget_cap", para_matters.projected_columns)

            para_inv = policy_pdp.evaluate_sql_access("paralegal", "invoices_overview")
            self.assertFalse(para_inv.allowed)
            self.assertEqual(para_inv.projected_columns, [])

            # Associate gets budget_cap but NOT partner_rate; partner gets partner_rate
            assoc_matters = policy_pdp.evaluate_sql_access("associate", "matters_overview")
            self.assertTrue(assoc_matters.allowed)
            self.assertIn("budget_cap", assoc_matters.projected_columns)
            self.assertNotIn("partner_rate", assoc_matters.projected_columns)

            partner_matters = policy_pdp.evaluate_sql_access("partner", "matters_overview")
            self.assertTrue(partner_matters.allowed)
            self.assertIn("partner_rate", partner_matters.projected_columns)

            # Data-driven router & SQL builder generate SQL purely from config + PDP columns
            matched_qid = match_sql_template_for_question("Show open matters in corporate law")
            self.assertEqual(matched_qid, "matters_overview")
            sql, cols = build_projected_sql(para_matters.projected_columns, matched_qid, role="paralegal")
            self.assertEqual(cols, para_matters.projected_columns)
            self.assertNotIn("partner_rate", sql)
            self.assertIn("FROM matters m", sql)

            # Output PEP honors law_firm rules
            blocked_out = enforce_output_policy(
                "paralegal",
                {"allowed": True, "answer": "The partner_rate for this matter is $950/hr.", "table": None, "hits": []},
            )
            self.assertFalse(blocked_out["allowed"])
            self.assertEqual(blocked_out["decision"], "DENY")

            # Ingestion PEP enforces sensitivity against paralegal vs partner doc types
            with self.assertRaises(PermissionError):
                enforce_ingestion_documents(
                    "partner",
                    [
                        {
                            "doc_key": "client:1",
                            "doc_type": "matter_summary",
                            "source_table": "clients",
                            "content": "Confidential client info",
                            "metadata": {},
                        }
                    ],
                    audit=False,
                )

            # Table-driven ingestion extracts law-firm rows using a temporary SQLite DB
            law_db = Path(self._tmp_dir.name) / "law_firm.sqlite"
            lconn = sqlite3.connect(law_db)
            lconn.execute(
                "CREATE TABLE matters (matter_id INTEGER PRIMARY KEY, matter_code TEXT, title TEXT, "
                "practice_area TEXT, status TEXT, opened_on TEXT, budget_cap REAL, partner_rate REAL)"
            )
            lconn.execute(
                "INSERT INTO matters VALUES (1, 'MAT-001', 'Acme Acquisition', 'M&A', 'Open', '2026-10-01', 50000, 950)"
            )
            lconn.commit()
            lconn.close()

            with patch.dict(os.environ, {"CRM_DB_PATH": str(law_db)}, clear=False):
                db_client._INITIALIZED_PATH = None
                docs = extract_corpus_documents()
                self.assertEqual(len(docs), 1)
                self.assertEqual(docs[0]["doc_key"], "matter:MAT-001")
                self.assertEqual(docs[0]["doc_type"], "matter_summary")
                self.assertEqual(docs[0]["source_table"], "matters")

        db_client._INITIALIZED_PATH = None

    def test_03_malformed_configs_rejected_and_fail_startup(self) -> None:
        bad_configs = {
            "unknown_role_in_sql": """
name: bad
roles:
  - name: reader
    title: Reader
    short_badge: Read
    summary: Read only
    allowed_resources: []
    denied_resources: []
    display_id: r@x.test
    avatar_initials: RD
    operator_ids: [r]
    pin_env: DEMO_PIN_R
    allowed_doc_types: [pub]
    allowed_schema_relations: [t]
doc_types:
  pub: { sensitivity: public, allowed_roles: [reader] }
tables:
  t:
    columns:
      id: { type: integer, sensitivity: public, allowed_roles: [reader] }
sql_templates:
  q1:
    title: Q1
    description: Q1
    resource: t
    from_clause: t
    order_by: id ASC
    columns_by_role:
      ghost_role: [id]
    column_expressions:
      id: t.id
""",
            "unknown_column_type": """
name: bad
roles:
  - name: reader
    title: Reader
    short_badge: Read
    summary: Read only
    allowed_resources: []
    denied_resources: []
    display_id: r@x.test
    avatar_initials: RD
    operator_ids: [r]
    pin_env: DEMO_PIN_R
    allowed_doc_types: [pub]
    allowed_schema_relations: [t]
doc_types:
  pub: { sensitivity: public, allowed_roles: [reader] }
tables:
  t:
    columns:
      id: { type: float64_invalid, sensitivity: public, allowed_roles: [reader] }
sql_templates:
  q1:
    title: Q1
    description: Q1
    resource: t
    from_clause: t
    order_by: id ASC
    columns_by_role:
      reader: [id]
    column_expressions:
      id: t.id
""",
            "unknown_column_in_sql_template": """
name: bad
roles:
  - name: reader
    title: Reader
    short_badge: Read
    summary: Read only
    allowed_resources: []
    denied_resources: []
    display_id: r@x.test
    avatar_initials: RD
    operator_ids: [r]
    pin_env: DEMO_PIN_R
    allowed_doc_types: [pub]
    allowed_schema_relations: [t]
doc_types:
  pub: { sensitivity: public, allowed_roles: [reader] }
tables:
  t:
    columns:
      id: { type: integer, sensitivity: public, allowed_roles: [reader] }
sql_templates:
  q1:
    title: Q1
    description: Q1
    resource: t
    from_clause: t
    order_by: id ASC
    columns_by_role:
      reader: [missing_col]
    column_expressions:
      id: t.id
""",
        }

        for label, yaml_text in bad_configs.items():
            cfg_path = Path(self._tmp_dir.name) / f"{label}.yaml"
            cfg_path.write_text(yaml_text, encoding="utf-8")
            with self.assertRaises(DomainConfigError, msg=f"Expected failure for {label}"):
                load_domain_config(cfg_path, reload=True)

        # Startup validation raises DomainConfigError cleanly when DOMAIN_CONFIG is malformed
        bad_startup_path = Path(self._tmp_dir.name) / "bad_startup.yaml"
        bad_startup_path.write_text("roles: [1, 2]\n", encoding="utf-8")
        with patch.dict(os.environ, {"DOMAIN_CONFIG": str(bad_startup_path)}, clear=False):
            with self.assertRaises(DomainConfigError):
                backend_main._validate_startup_config()
            with self.assertRaises(DomainConfigError):
                with TestClient(backend_main.app):
                    pass


if __name__ == "__main__":
    unittest.main()
