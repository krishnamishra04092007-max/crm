from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.db import client as db_client
from backend.llm.chat_client import ask_gemma_llm
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import session as pep_session
from backend.query.context import (
    build_projected_sql_with_params,
    compute_table_facts,
    detect_category_intent,
    match_sql_template_for_question,
    parse_month_window,
    parse_requested_months,
)


class AnalyticsAccuracyTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_analytics_test_")
        cls._tmp_db = Path(cls._tmp_dir.name) / "test_ecommerce_crm.sqlite"
        shutil.copy2(db_client.DB_PATH, cls._tmp_db)

        cls._orig_crm_db_env = os.environ.get("CRM_DB_PATH")
        os.environ["CRM_DB_PATH"] = str(cls._tmp_db)
        db_client._INITIALIZED_PATH = None

        os.environ.setdefault("RBAC_SESSION_SECRET", "test-only-32-plus-byte-session-secret-key-2026")
        os.environ["DEMO_PIN_INTERN"] = "TEST-INT-2026"
        os.environ["DEMO_PIN_ANALYST"] = "TEST-ANL-2026"
        os.environ["DEMO_PIN_MANAGER"] = "TEST-MGR-2026"

        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._orig_crm_db_env is None:
            os.environ.pop("CRM_DB_PATH", None)
        else:
            os.environ["CRM_DB_PATH"] = cls._orig_crm_db_env
        db_client._INITIALIZED_PATH = None
        cls._tmp_dir.cleanup()

    def setUp(self) -> None:
        self.client.cookies.clear()

    def _auth_headers(self, role: str) -> dict[str, str]:
        token, _ = pep_session.create_session_token(role, policy_pdp.DEMO_CREDENTIALS[role]["display_id"])
        return {"Authorization": f"Bearer {token}"}

    def test_01_latest_n_months_returns_newest_in_ascending_order(self) -> None:
        self.assertEqual(parse_month_window("show last 3 months sales"), (3, True))
        self.assertEqual(parse_month_window("revenue last month"), (1, True))
        self.assertEqual(parse_month_window("sales this month"), (1, False))
        self.assertEqual(parse_month_window("monthly revenue trend"), (None, False))
        self.assertEqual(parse_requested_months("show last 3 months sales"), 3)

        captured_ctx: list[str] = []

        async def capturing_llm(**kwargs):
            captured_ctx.append(kwargs.get("context_summary", ""))
            return "Revenue trend summary.", "mocked-llm"

        class _Dec21Date(date):
            @classmethod
            def today(cls) -> "_Dec21Date":
                return cls(2026, 12, 21)

        # "last 3 months" excludes partial current month (2026-12-01) and returns 3 complete months in ASC order
        with patch("backend.query.pipeline.date", _Dec21Date), patch(
            "backend.query.context.date", _Dec21Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend for the last 3 months"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["allowed"])
        rows = body["table"]["rows"]
        self.assertEqual(len(rows), 3)
        months = [r["sales_month"] for r in rows]
        self.assertEqual(months, ["2026-09-01", "2026-10-01", "2026-11-01"])
        self.assertEqual(months, sorted(months))
        self.assertNotIn("month to date (partial)", captured_ctx[0])

        # "last month" drops partial 2026-12-01 and returns 2026-11-01 (latest complete month)
        for last_q in (
            "What was revenue last month?",
            "what was last months sales",
            "last month's sales",
        ):
            captured_ctx.clear()
            with patch("backend.query.pipeline.date", _Dec21Date), patch(
                "backend.query.context.date", _Dec21Date
            ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm):
                res_last = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers("intern"),
                    json={"question": last_q},
                )
            self.assertEqual(res_last.status_code, 200)
            last_rows = res_last.json()["table"]["rows"]
            self.assertEqual([r["sales_month"] for r in last_rows], ["2026-11-01"], msg=last_q)

        for phrase in ("previous months", "past month", "lastmonth", "last-month"):
            self.assertEqual(parse_month_window(phrase), (1, True), msg=phrase)

        # "this month" returns current partial month 2026-12-01 labelled month to date (partial)
        captured_ctx.clear()
        with patch("backend.query.pipeline.date", _Dec21Date), patch(
            "backend.query.context.date", _Dec21Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm):
            res_this = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "What is revenue this month?"},
            )
        self.assertEqual(res_this.status_code, 200)
        this_rows = res_this.json()["table"]["rows"]
        self.assertEqual([r["sales_month"] for r in this_rows], ["2026-12-01"])
        self.assertIn("month to date (partial)", captured_ctx[0])

        # Default trend query returns all 9 months (up to 12) and sends all to LLM (not capped at 5)
        captured_ctx.clear()
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm):
            res_all = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        self.assertEqual(res_all.status_code, 200)
        all_rows = res_all.json()["table"]["rows"]
        self.assertEqual(len(all_rows), 9)
        self.assertEqual([r["sales_month"] for r in all_rows], sorted(r["sales_month"] for r in all_rows))
        self.assertIn("2026-12-01", captured_ctx[0])
        self.assertIn("2026-04-01", captured_ctx[0])
        self.assertIn("Computed facts", captured_ctx[0])

    def test_02_computed_facts_best_worst_mom_and_partial_month(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-10-01", "total_orders": 200, "unique_customers": 120, "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "total_orders": 300, "unique_customers": 180, "net_merchandise_sales": 150000.0},
                {"sales_month": "2026-12-01", "total_orders": 90, "unique_customers": 60, "net_merchandise_sales": 50000.0},
            ],
        }
        # When today is in 2026-12, 2026-12 is labeled month to date (partial) and excluded from best/worst
        facts_partial = compute_table_facts(table, today=date(2026, 12, 21))
        self.assertIn("month to date (partial)", facts_partial)
        self.assertIn("best month=2026-11 ($150,000.00)", facts_partial)
        self.assertIn("worst month=2026-10 ($100,000.00)", facts_partial)
        self.assertIn("total=$300,000.00", facts_partial)
        self.assertIn("MoM change (2026-11 -> 2026-12): -$100,000.00 (-66.67%)", facts_partial)
        # unique_customers must NOT print total= or best/worst; latest and MoM only
        uc_line = next(line for line in facts_partial.splitlines() if line.startswith("- unique_customers:"))
        self.assertNotIn("total=", uc_line)
        self.assertNotIn("best month=", uc_line)
        self.assertIn("latest=2026-12 (month to date (partial)) (60)", uc_line)
        self.assertIn("MoM change (2026-11 -> 2026-12): -120 (-66.67%)", uc_line)

        # When today is in 2027-01 and 2026-12 has >= 50% of prev-3 median, 2026-12 is complete and becomes worst month
        complete_table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-10-01", "total_orders": 200, "unique_customers": 120, "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "total_orders": 300, "unique_customers": 180, "net_merchandise_sales": 150000.0},
                {"sales_month": "2026-12-01", "total_orders": 160, "unique_customers": 100, "net_merchandise_sales": 80000.0},
            ],
        }
        facts_complete = compute_table_facts(complete_table, today=date(2027, 1, 5))
        self.assertNotIn("month to date (partial)", facts_complete)
        self.assertIn("worst month=2026-12 ($80,000.00)", facts_complete)

    def test_03_category_detection_bound_params_unknown_category_and_rbac(self) -> None:
        # 1. Config-driven category detection with scoring and tie-breaking
        status1, cat1, all_cats = detect_category_intent("electronics sales last 3 months")
        self.assertEqual(status1, "match")
        self.assertEqual(cat1, "Electronics")
        self.assertGreaterEqual(len(all_cats), 8)

        status2, cat2, _ = detect_category_intent("home and kitchen sales")
        self.assertEqual(status2, "match")
        self.assertEqual(cat2, "Home & Kitchen")

        # "smart home sales" -> Smart Home & IoT (score 2 vs 1 for Home & Kitchen)
        status3, cat3, _ = detect_category_intent("smart home sales")
        self.assertEqual(status3, "match")
        self.assertEqual(cat3, "Smart Home & IoT")

        # "iot device sales" -> Smart Home & IoT (3-char "iot" whole-word match; "device" not treated as unknown)
        status4, cat4, _ = detect_category_intent("iot device sales")
        self.assertEqual(status4, "match")
        self.assertEqual(cat4, "Smart Home & IoT")

        # "home sales" -> ambiguous tie between Home & Kitchen and Smart Home & IoT
        status5, cat5, tied5 = detect_category_intent("home sales")
        self.assertEqual(status5, "ambiguous")
        self.assertIsNone(cat5)
        self.assertEqual(tied5, ["Home & Kitchen", "Smart Home & IoT"])

        async def fake_ambig_llm(**kwargs):
            return "Should not be called for ambiguous category.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fake_ambig_llm):
            ambig_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "home sales"},
            )
        self.assertEqual(ambig_res.status_code, 200)
        ambig_body = ambig_res.json()
        self.assertTrue(ambig_body["allowed"])
        self.assertIsNone(ambig_body["table"])
        self.assertIn("Home & Kitchen", ambig_body["answer"])
        self.assertIn("Smart Home & IoT", ambig_body["answer"])
        self.assertIn("Which category", ambig_body["answer"])

        # 2. "sales by category" routes to category_sales_summary BEFORE generic "sales"
        self.assertEqual(match_sql_template_for_question("sales by category"), "category_sales_summary")
        self.assertEqual(match_sql_template_for_question("show sales for each category"), "category_sales_summary")

        # 3. Bound parameter safety: SQL injection string never appears in SQL string
        malicious_cat = "Electronics'; DROP TABLE rag_chunks;--"
        sql, cols, params = build_projected_sql_with_params(
            ["sales_month", "category_name", "units_sold", "total_revenue"],
            "category_sales_summary",
            filter_values={"category_name": malicious_cat},
            months_limit=3,
        )
        self.assertNotIn("DROP TABLE", sql)
        self.assertNotIn("Electronics", sql)
        self.assertIn("?", sql)
        self.assertEqual(params, [malicious_cat, 3])

        # 4. Synonym matching, ambiguous synonym tie ("appliances"), unknown category ("toys"), and filler-only fallback
        st_app, val_app, tied_app = detect_category_intent("last months sales in different appliances")
        self.assertEqual(st_app, "ambiguous")
        self.assertIsNone(val_app)
        self.assertEqual(set(tied_app), {"Home & Kitchen", "Smart Home & IoT"})

        st_gad, val_gad, _ = detect_category_intent("gadgets sales last 3 months")
        self.assertEqual(st_gad, "match")
        self.assertEqual(val_gad, "Electronics")

        st_cloth, val_cloth, _ = detect_category_intent("clothing revenue")
        self.assertEqual(st_cloth, "match")
        self.assertEqual(val_cloth, "Apparel")

        st_filler, val_filler, _ = detect_category_intent("sales for every type of products")
        self.assertEqual(st_filler, "none")
        self.assertIsNone(val_filler)

        # Synonym whose key is not a real category is ignored with a logged warning
        from dataclasses import replace
        from backend.domain.loader import get_domain_config
        from backend.domain.schema import CategoryDimensionConfig
        from backend.query.context import _get_category_synonyms

        real_cfg = get_domain_config()
        fake_dim = CategoryDimensionConfig(
            name="product_category",
            table=real_cfg.category_dimensions["product_category"].table,
            column=real_cfg.category_dimensions["product_category"].column,
            synonyms={"NonExistentCategory": ("foo",), "Electronics": ("gadgets",)},
        )
        fake_cfg = replace(real_cfg, category_dimensions={"product_category": fake_dim})
        with patch("backend.query.context.get_domain_config", return_value=fake_cfg), self.assertLogs(
            "backend.query.context", level="WARNING"
        ) as log_cm:
            resolved_syns = _get_category_synonyms("product_category", ["Electronics", "Apparel"])
        self.assertEqual(resolved_syns, {"Electronics": ("gadgets",)})
        self.assertTrue(any("NonExistentCategory" in msg for msg in log_cm.output))

        # Ambiguous synonym ("appliances") lists ONLY the tied categories
        async def fake_llm(**kwargs):
            return "Should not be called for clarification.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fake_llm):
            app_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show last months sales in different appliances"},
            )
        self.assertEqual(app_res.status_code, 200)
        app_body = app_res.json()
        self.assertTrue(app_body["allowed"])
        self.assertIsNone(app_body["table"])
        self.assertIn("Home & Kitchen", app_body["answer"])
        self.assertIn("Smart Home & IoT", app_body["answer"])
        self.assertNotIn("Electronics", app_body["answer"])
        self.assertNotIn("Apparel", app_body["answer"])

        # Unknown category ("toys") lists all categories with NO "Closest match" suggestion
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fake_llm):
            unk_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show toys sales"},
            )
        self.assertEqual(unk_res.status_code, 200)
        unk_body = unk_res.json()
        self.assertTrue(unk_body["allowed"])
        self.assertIsNone(unk_body["table"])
        self.assertIn('I don\'t have a category called "toys".', unk_body["answer"])
        self.assertIn("Electronics", unk_body["answer"])
        self.assertIn("Home & Kitchen", unk_body["answer"])
        self.assertNotIn("Closest match", unk_body["answer"])
        self.assertIn("Which category", unk_body["answer"])

        # 5. Filtered category query + Output PEP across all 3 roles; no profit/cost columns for any role
        async def ok_llm(**kwargs):
            return "Electronics sales totaled $100,000.", "mocked-llm"

        for role in ("intern", "analyst", "manager"):
            with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
                cat_res = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers(role),
                    json={"question": "electronics sales last 3 months"},
                )
            self.assertEqual(cat_res.status_code, 200)
            cat_body = cat_res.json()
            self.assertTrue(cat_body["allowed"], f"Output PEP should allow category response for {role}")
            self.assertEqual(cat_body["table"]["query_id"], "category_sales_summary")
            self.assertEqual(
                cat_body["table"]["columns"],
                ["sales_month", "category_name", "units_sold", "total_revenue"],
            )
            self.assertEqual(len(cat_body["table"]["rows"]), 3)
            self.assertTrue(all(r["category_name"] == "Electronics" for r in cat_body["table"]["rows"]))

        # 6. Sales by category returns all 8 categories without profit/cost columns
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            by_cat_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "sales by category"},
            )
        self.assertEqual(by_cat_res.status_code, 200)
        by_cat_body = by_cat_res.json()
        self.assertTrue(by_cat_body["allowed"])
        self.assertEqual(by_cat_body["table"]["query_id"], "category_sales_summary")
        self.assertGreaterEqual(len({r["category_name"] for r in by_cat_body["table"]["rows"]}), 8)

    def test_04_dollar_sign_escapes_stripped_in_chat_client(self) -> None:
        class FakeResp:
            status_code = 200

            @staticmethod
            def json():
                return {"message": {"content": r"Total sales were \$174,039.86 in November."}}

        class FakeAsyncClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def post(self, url, json=None):
                return FakeResp()

        import asyncio

        with patch("backend.llm.chat_client.httpx.AsyncClient", FakeAsyncClient):
            answer, model = asyncio.run(
                ask_gemma_llm(role="intern", question="sales?", history=[], context_summary="ok")
            )
        self.assertEqual(answer, "Total sales were $174,039.86 in November.")
        self.assertNotIn(r"\$", answer or "")

    def test_05_fallback_wording_partial_vs_complete_month(self) -> None:
        from backend.query.context import synthesize_natural_answer

        class _Dec23Date(date):
            @classmethod
            def today(cls) -> "_Dec23Date":
                return cls(2026, 12, 23)

        class _Jan15Date(date):
            @classmethod
            def today(cls) -> "_Jan15Date":
                return cls(2027, 1, 15)

        partial_table = {
            "query_id": "monthly_revenue_trend",
            "title": "Monthly Revenue Trend",
            "columns": ["sales_month", "total_orders", "net_merchandise_sales", "avg_order_value"],
            "rows": [
                {"sales_month": "2026-10-01", "total_orders": 200, "net_merchandise_sales": 100000.0, "avg_order_value": 500.0},
                {"sales_month": "2026-11-01", "total_orders": 300, "net_merchandise_sales": 150000.0, "avg_order_value": 500.0},
                {"sales_month": "2026-12-01", "total_orders": 90, "net_merchandise_sales": 50000.0, "avg_order_value": 555.56},
            ],
        }
        with patch("backend.query.context.date", _Dec23Date):
            partial_ans = synthesize_natural_answer(
                role="manager",
                question="Monthly revenue trend",
                table_data=partial_table,
                hits=[],
                crm_summary="",
                crm_open_deals={"cnt": 0, "val": 0},
            )
        self.assertIn("the month to date (2026-12, partial) generated $50,000.00", partial_ans)
        self.assertNotIn("latest shown month", partial_ans)

        complete_table = {
            "query_id": "monthly_revenue_trend",
            "title": "Monthly Revenue Trend",
            "columns": ["sales_month", "total_orders", "net_merchandise_sales", "avg_order_value"],
            "rows": [
                {"sales_month": "2026-10-01", "total_orders": 200, "net_merchandise_sales": 100000.0, "avg_order_value": 500.0},
                {"sales_month": "2026-11-01", "total_orders": 300, "net_merchandise_sales": 150000.0, "avg_order_value": 500.0},
                {"sales_month": "2026-12-01", "total_orders": 160, "net_merchandise_sales": 80000.0, "avg_order_value": 500.0},
            ],
        }
        with patch("backend.query.context.date", _Jan15Date):
            complete_ans = synthesize_natural_answer(
                role="manager",
                question="Monthly revenue trend",
                table_data=complete_table,
                hits=[],
                crm_summary="",
                crm_open_deals={"cnt": 0, "val": 0},
            )
        expected_complete = (
            "Across the 3 months shown above, net merchandise sales totaled $330,000 across 660 orders.\n\n"
            "The peak month shown is 2026-11 ($150,000.00 from 300 orders), "
            "and the latest shown month (2026-12) generated $80,000.00 "
            "with an average order value of $500.00."
        )
        self.assertEqual(complete_ans, expected_complete)


if __name__ == "__main__":
    unittest.main()
