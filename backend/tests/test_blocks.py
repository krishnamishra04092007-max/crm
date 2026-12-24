from __future__ import annotations

import json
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
from backend.query.context import compute_table_facts


class BlocksTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_blocks_test_")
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

    def test_01_time_series_metric_and_line_chart_with_forecast_and_partial_month(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "title": "Monthly Revenue Trend",
            "columns": ["sales_month", "total_orders", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-09-01", "total_orders": 150, "net_merchandise_sales": 90000.0},
                {"sales_month": "2026-10-01", "total_orders": 200, "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "total_orders": 220, "net_merchandise_sales": 120000.0},
                {"sales_month": "2026-12-01", "total_orders": 50, "net_merchandise_sales": 25000.0},
                {"sales_month": "2027-01 (forecast)", "total_orders": None, "net_merchandise_sales": 130000.0},
            ],
        }
        fc = {"insufficient_data": False, "forecast": [130000.0], "low": [110000.0], "high": [150000.0], "months_used": 3}
        blocks = build_blocks(table, forecast=fc, today=date(2026, 12, 22))
        self.assertTrue(validate_blocks(blocks, table, forecast=fc, today=date(2026, 12, 22)))

        metrics = [b for b in blocks if b["type"] == "metric"]
        self.assertGreaterEqual(len(metrics), 3)

        line_charts = [b for b in blocks if b["type"] == "line_chart"]
        self.assertEqual(len(line_charts), 1)
        pts = line_charts[0]["series"][0]["points"]
        x_labels = [p["x"] for p in pts]
        # Partial 2026-12 excluded from line chart; 2027-01 marked forecast=True
        self.assertNotIn("2026-12", x_labels)
        self.assertEqual(x_labels, ["2026-09", "2026-10", "2026-11", "2027-01"])
        self.assertFalse(pts[0]["forecast"])
        self.assertTrue(pts[-1]["forecast"])

        notices = [b for b in blocks if b["type"] == "notice"]
        self.assertTrue(any("2026-12" in n["text"] for n in notices))
        self.assertTrue(any("Forecast is a trend estimate" in n["text"] for n in notices))

    def test_02_category_table_bar_chart_sorted_max_10(self) -> None:
        rows = [
            {"category_name": f"Cat-{i}", "total_revenue": float(i * 1000)}
            for i in range(1, 14)
        ]
        table = {
            "query_id": "category_sales_summary",
            "title": "Category Sales Summary",
            "columns": ["category_name", "total_revenue"],
            "rows": rows,
        }
        blocks = build_blocks(table)
        self.assertTrue(validate_blocks(blocks, table))
        bar_charts = [b for b in blocks if b["type"] == "bar_chart"]
        self.assertEqual(len(bar_charts), 1)
        pts = bar_charts[0]["series"][0]["points"]
        self.assertEqual(len(pts), 10)
        self.assertEqual(pts[0]["x"], "Cat-13")
        self.assertEqual(pts[0]["y"], 13000.0)
        self.assertEqual(pts[-1]["x"], "Cat-4")

    def test_03_fewer_than_3_time_points_no_line_chart(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "title": "Monthly Revenue Trend",
            "columns": ["sales_month", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-10-01", "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "net_merchandise_sales": 120000.0},
            ],
        }
        blocks = build_blocks(table, today=date(2027, 1, 15))
        self.assertFalse(any(b["type"] == "line_chart" for b in blocks))
        self.assertTrue(any(b["type"] == "table" for b in blocks))

    def test_04_intern_vs_manager_blocks_only_contain_allowed_columns(self) -> None:
        async def ok_llm(**kwargs):
            return "Summary.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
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
        b_int = res_int.json()
        b_mgr = res_mgr.json()
        int_cols = set(b_int["table"]["columns"])
        mgr_cols = set(b_mgr["table"]["columns"])
        self.assertIn("net_merchandise_sales", int_cols)
        self.assertNotIn("unit_cost", int_cols)
        self.assertTrue(validate_blocks(b_int["blocks"], b_int["table"]))
        self.assertTrue(validate_blocks(b_mgr["blocks"], b_mgr["table"]))
        int_tbl_block = next(b for b in b_int["blocks"] if b["type"] == "table")
        self.assertEqual(set(int_tbl_block["columns"]), int_cols)
        self.assertEqual(set(next(b for b in b_mgr["blocks"] if b["type"] == "table")["columns"]), mgr_cols)

    def test_05_denied_payload_has_empty_blocks(self) -> None:
        res = self.client.post(
            "/api/copilot/ask",
            headers=self._auth_headers("intern"),
            json={"question": "Show customer emails and PII"},
        )
        body = res.json()
        self.assertFalse(body["allowed"])
        self.assertEqual(body["blocks"], [])

    def test_06_validate_blocks_rejects_ungrounded_value_or_unprojected_column(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-09-01", "net_merchandise_sales": 90000.0},
                {"sales_month": "2026-10-01", "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "net_merchandise_sales": 120000.0},
            ],
        }
        bad_val_blocks = [
            {
                "type": "line_chart",
                "title": "Bad",
                "x": "sales_month",
                "series": [{"name": "net_merchandise_sales", "points": [{"x": "2026-09", "y": 9999999.0, "forecast": False}]}],
                "y_format": "currency",
            }
        ]
        self.assertFalse(validate_blocks(bad_val_blocks, table))

        bad_col_blocks = [
            {
                "type": "table",
                "columns": ["sales_month", "unit_cost"],
                "rows": [{"sales_month": "2026-09-01", "unit_cost": 10.0}],
            }
        ]
        self.assertFalse(validate_blocks(bad_col_blocks, table))

    def test_07_compute_table_facts_byte_for_byte_unchanged(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-10-01", "total_orders": 200, "unique_customers": 120, "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "total_orders": 300, "unique_customers": 180, "net_merchandise_sales": 150000.0},
                {"sales_month": "2026-12-01", "total_orders": 90, "unique_customers": 60, "net_merchandise_sales": 50000.0},
            ],
        }
        expected = (
            "Computed facts (use these exact figures; do not recalculate extremes yourself):\n"
            "- total_orders: total (incl. month to date)=590; best month=2026-11 (300); worst month=2026-10 (200); "
            "month to date, partial=2026-12 (90); MoM change (2026-10 -> 2026-11, complete months): +100 (+50.00%).\n"
            "- unique_customers: month to date, partial=2026-12 (60); MoM change (2026-10 -> 2026-11, complete months): +60 (+50.00%).\n"
            "- net_merchandise_sales: total (incl. month to date)=$300,000.00; best month=2026-11 ($150,000.00); "
            "worst month=2026-10 ($100,000.00); month to date, partial=2026-12 ($50,000.00); "
            "MoM change (2026-10 -> 2026-11, complete months): +$50,000.00 (+50.00%)."
        )
        self.assertEqual(compute_table_facts(table, today=date(2026, 12, 21)), expected)

    def test_08_ask_and_ask_stream_return_blocks_and_preserve_order(self) -> None:
        async def ok_llm(**kwargs):
            return "Monthly revenue summary.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            res_ask = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
            res_stream = self.client.post(
                "/api/copilot/ask-stream",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )

        body_ask = res_ask.json()
        self.assertIn("blocks", body_ask)
        self.assertTrue(len(body_ask["blocks"]) > 0)

        events = [json.loads(line) for line in res_stream.text.strip().splitlines() if line.strip()]
        self.assertEqual([e["event"] for e in events], ["meta", "answer", "done"])
        self.assertIn("blocks", events[0])
        self.assertTrue(len(events[0]["blocks"]) > 0)


if __name__ == "__main__":
    unittest.main()
