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
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import session as pep_session
from backend.query.blocks import build_blocks, validate_blocks
from backend.query.cache import clear_all_caches


class _Dec23Date(date):
    @classmethod
    def today(cls) -> "_Dec23Date":
        return cls(2026, 12, 23)


class ChartRelevanceTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_chart_rel_test_")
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
        clear_all_caches()

    def _auth_headers(self, role: str) -> dict[str, str]:
        token, _ = pep_session.create_session_token(role, policy_pdp.DEMO_CREDENTIALS[role]["display_id"])
        return {"Authorization": f"Bearer {token}"}

    def test_01_forecast_electronics_revenue_8_actual_plus_1_forecast_with_range(self) -> None:
        async def ok_llm(**kwargs):
            return "Forecast looks steady.\nPREDICTION: 25000.00", "mocked-llm"

        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ), patch("backend.query.blocks.date", _Dec23Date), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm
        ):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "forecast electronics revenue next month"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["allowed"])
        charts = [b for b in body["blocks"] if b["type"] == "line_chart"]
        self.assertEqual(len(charts), 1)
        chart = charts[0]
        self.assertTrue(chart["title"].startswith("Electronics · "))
        self.assertEqual(chart["series"][0]["name"], "total_revenue")
        pts = chart["series"][0]["points"]
        self.assertEqual(len(pts), 9)
        self.assertEqual(sum(1 for p in pts if not p["forecast"]), 8)
        self.assertEqual(sum(1 for p in pts if p["forecast"]), 1)
        fc_pt = pts[-1]
        self.assertIn("low", fc_pt)
        self.assertIn("high", fc_pt)
        self.assertLessEqual(fc_pt["low"], fc_pt["y"])
        self.assertGreaterEqual(fc_pt["high"], fc_pt["y"])

    def test_02_forecast_electronics_units_uses_units_sold_and_units_metrics(self) -> None:
        async def ok_llm(**kwargs):
            return "Units forecast.\nPREDICTION: 50.00", "mocked-llm"

        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ), patch("backend.query.blocks.date", _Dec23Date), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm
        ):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "predict electronics units next month"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        charts = [b for b in body["blocks"] if b["type"] == "line_chart"]
        self.assertEqual(len(charts), 1)
        self.assertEqual(charts[0]["series"][0]["name"], "units_sold")
        self.assertEqual(charts[0]["title"], "Electronics · Units Sold")
        self.assertTrue(charts[0]["series"][0]["points"][-1]["forecast"])
        metric_labels = [b["label"] for b in body["blocks"] if b["type"] == "metric"]
        self.assertIn("Latest Units Sold", metric_labels)
        self.assertIn("Total Units Sold", metric_labels)
        self.assertFalse(any("Revenue" in lbl for lbl in metric_labels))

    def test_03_forecast_total_orders_uses_total_orders(self) -> None:
        async def ok_llm(**kwargs):
            return "Orders forecast.\nPREDICTION: 200.00", "mocked-llm"

        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ), patch("backend.query.blocks.date", _Dec23Date), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm
        ):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "forecast total orders next month"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        charts = [b for b in body["blocks"] if b["type"] == "line_chart"]
        self.assertEqual(len(charts), 1)
        self.assertEqual(charts[0]["series"][0]["name"], "total_orders")
        self.assertTrue(charts[0]["series"][0]["points"][-1]["forecast"])

    def test_04_non_forecast_units_vs_sales_chart_column(self) -> None:
        async def ok_llm(**kwargs):
            return "Summary.", "mocked-llm"

        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ), patch("backend.query.blocks.date", _Dec23Date), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm
        ):
            res_units = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "units sold of electronics last 6 months"},
            )
            res_sales = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "electronics sales last 6 months"},
            )
        lc_units = next(b for b in res_units.json()["blocks"] if b["type"] == "line_chart")
        lc_sales = next(b for b in res_sales.json()["blocks"] if b["type"] == "line_chart")
        self.assertEqual(lc_units["series"][0]["name"], "units_sold")
        self.assertEqual(lc_sales["series"][0]["name"], "total_revenue")

    def test_05_total_revenue_label_has_no_doubled_total(self) -> None:
        table = {
            "query_id": "category_sales_summary",
            "columns": ["sales_month", "category_name", "total_revenue"],
            "rows": [
                {"sales_month": "2026-09-01", "category_name": "Electronics", "total_revenue": 10000.0},
                {"sales_month": "2026-10-01", "category_name": "Electronics", "total_revenue": 12000.0},
                {"sales_month": "2026-11-01", "category_name": "Electronics", "total_revenue": 15000.0},
            ],
        }
        blocks = build_blocks(table, value_column="total_revenue", scope_label="Electronics", today=_Dec23Date(2026, 12, 23))
        labels = [b["label"] for b in blocks if b["type"] == "metric"]
        self.assertIn("Total Revenue", labels)
        self.assertFalse(any("Total Total" in lbl for lbl in labels))

    def test_06_validate_blocks_rejects_bad_forecast_range_and_unprojected_col(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-09-01", "net_merchandise_sales": 90000.0},
                {"sales_month": "2026-10-01", "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "net_merchandise_sales": 120000.0},
                {"sales_month": "2027-01 (forecast)", "net_merchandise_sales": 130000.0},
            ],
        }
        fc = {"insufficient_data": False, "forecast": [130000.0], "low": [110000.0], "high": [150000.0], "months_used": 3}
        bad_range = [
            {
                "type": "line_chart",
                "title": "Net Merchandise Sales",
                "x": "sales_month",
                "series": [
                    {
                        "name": "net_merchandise_sales",
                        "points": [
                            {"x": "2026-09", "y": 90000.0, "forecast": False},
                            {"x": "2026-10", "y": 100000.0, "forecast": False},
                            {"x": "2026-11", "y": 120000.0, "forecast": False},
                            {"x": "2027-01", "y": 130000.0, "forecast": True, "low": 1000.0, "high": 999999.0},
                        ],
                    }
                ],
                "y_format": "currency",
            }
        ]
        self.assertFalse(validate_blocks(bad_range, table, forecast=fc))

        bad_col = [
            {
                "type": "table",
                "columns": ["sales_month", "unit_cost"],
                "rows": [{"sales_month": "2026-09-01", "unit_cost": 10.0}],
            }
        ]
        self.assertFalse(validate_blocks(bad_col, table, forecast=fc))

    def test_07_intern_vs_manager_projected_columns_and_denied_empty_blocks(self) -> None:
        async def ok_llm(**kwargs):
            return "Summary.", "mocked-llm"

        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            res_int = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
            res_mgr = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("manager"),
                json={"question": "Show monthly revenue trend"},
            )
            res_deny = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "show customer emails and PII"},
            )
        b_int = res_int.json()
        b_mgr = res_mgr.json()
        int_tbl = next(b for b in b_int["blocks"] if b["type"] == "table")
        mgr_tbl = next(b for b in b_mgr["blocks"] if b["type"] == "table")
        self.assertNotIn("gross_billed_amount", int_tbl["columns"])
        self.assertIn("gross_billed_amount", mgr_tbl["columns"])
        self.assertFalse(res_deny.json()["allowed"])
        self.assertEqual(res_deny.json()["blocks"], [])


if __name__ == "__main__":
    unittest.main()
