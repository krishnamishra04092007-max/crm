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
from backend.query.context import (
    build_deterministic_lookup_answer,
    compute_structured_table_facts,
    compute_table_facts,
)


class _Dec23Date(date):
    @classmethod
    def today(cls) -> "_Dec23Date":
        return cls(2026, 12, 23)


class _Jan15Date(date):
    @classmethod
    def today(cls) -> "_Jan15Date":
        return cls(2027, 1, 15)


class PartialMonthFactsTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_partial_month_test_")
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

    def test_01_nine_months_partial_newest_month_cards_facts_and_answer(self) -> None:
        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ):
            res_ask = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("manager"),
                json={"question": "Show monthly revenue"},
            )
            self.assertEqual(res_ask.status_code, 200)
            payload = res_ask.json()

            res_stream = self.client.post(
                "/api/copilot/ask-stream",
                headers=self._auth_headers("manager"),
                json={"question": "Show monthly revenue"},
            )
            self.assertEqual(res_stream.status_code, 200)
            events = [json.loads(line) for line in res_stream.text.splitlines() if line.strip()]
            meta_ev = next(ev for ev in events if ev["event"] == "meta")
            ans_ev = next(ev for ev in events if ev["event"] == "answer")

        self.assertEqual(payload["blocks"], meta_ev["blocks"])
        self.assertEqual(payload["steps"], ans_ev["steps"])
        self.assertEqual(payload["answer"], ans_ev["text"])

        rows = payload["table"]["rows"]
        self.assertEqual(len(rows), 9)
        ordered = sorted(rows, key=lambda r: r["sales_month"])
        primary_col = "net_merchandise_sales" if "net_merchandise_sales" in payload["table"]["columns"] else "total_revenue"

        complete_rows = ordered[:-1]
        partial_row = ordered[-1]
        self.assertEqual(partial_row["sales_month"][:7], "2026-12")

        prev2_val = float(complete_rows[-2][primary_col])
        prev1_val = float(complete_rows[-1][primary_col])
        expected_mom_diff = prev1_val - prev2_val
        expected_mom_pct = (expected_mom_diff / prev2_val) * 100.0
        expected_total = sum(float(r[primary_col]) for r in ordered)
        expected_best = max(complete_rows, key=lambda r: float(r[primary_col]))

        metric_cards = [b for b in payload["blocks"] if b["type"] == "metric"]
        self.assertEqual(metric_cards[0]["label"], "Month to date (2026-12)")
        self.assertEqual(metric_cards[0]["detail"], "partial month, not compared")
        self.assertEqual(metric_cards[0]["tone"], "neutral")
        self.assertEqual(metric_cards[0]["value"], f"${float(partial_row[primary_col]):,.2f}")

        mom_card = next(b for b in metric_cards if b["label"] == "MoM Change")
        sign = "+" if expected_mom_diff >= 0 else ""
        self.assertEqual(mom_card["value"], f"{sign}{expected_mom_pct:.2f}%")
        self.assertIn(f"{complete_rows[-2]['sales_month'][:7]} -> {complete_rows[-1]['sales_month'][:7]}", mom_card["detail"])
        self.assertNotIn("2026-12", mom_card["detail"])

        best_card = next(b for b in metric_cards if b["label"] == "Best Month")
        self.assertEqual(best_card["detail"], expected_best["sales_month"][:7])
        self.assertNotEqual(best_card["detail"], "2026-12")

        total_card = next(b for b in metric_cards if b["label"].startswith("Total "))
        self.assertEqual(total_card["value"], f"${expected_total:,.2f}")
        self.assertEqual(total_card["detail"], "9 months (incl. month to date)")

        # No partial-month MoM figure anywhere in cards or answer
        self.assertNotIn("2026-11 -> 2026-12", json.dumps(payload["blocks"]))
        self.assertNotIn("2026-11 -> 2026-12", payload["answer"])
        self.assertIn("month to date, partial=2026-12", payload["answer"])
        self.assertIn("complete months", payload["answer"])
        self.assertNotIn("latest=", payload["answer"])

        # validate_blocks accepts the new Month to date label and rejects fabricated values
        self.assertTrue(validate_blocks(payload["blocks"], payload["table"], today=date(2026, 12, 23)))
        bad_blocks = list(payload["blocks"]) + [
            {"type": "metric", "label": "Month to date (2026-12)", "value": "$999,999.99", "detail": "fake", "tone": "neutral"}
        ]
        self.assertFalse(validate_blocks(bad_blocks, payload["table"], today=date(2026, 12, 23)))

    def test_02_two_months_partial_omits_mom_card_and_unique_has_no_total(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-11-01", "total_orders": 300, "unique_customers": 180, "net_merchandise_sales": 150000.0},
                {"sales_month": "2026-12-01", "total_orders": 50, "unique_customers": 30, "net_merchandise_sales": 25000.0},
            ],
        }
        structured = compute_structured_table_facts(table, today=date(2026, 12, 23))
        self.assertIsNotNone(structured)
        assert structured is not None
        for m in structured["metrics"]:
            self.assertTrue(m["is_partial"])
            self.assertIsNone(m["mom_pct"])
            self.assertIsNone(m["mom_diff"])
            self.assertEqual(m["partial_month"], "2026-12-01")
        uc = next(m for m in structured["metrics"] if m["column"] == "unique_customers")
        self.assertIsNone(uc["total_val"])

        blocks = build_blocks(table, today=date(2026, 12, 23))
        metric_cards = [b for b in blocks if b["type"] == "metric"]
        self.assertFalse(any(b["label"] == "MoM Change" for b in metric_cards))
        self.assertEqual(metric_cards[0]["label"], "Month to date (2026-12)")
        self.assertEqual(metric_cards[0]["tone"], "neutral")
        self.assertTrue(validate_blocks(blocks, table, today=date(2026, 12, 23)))

        facts = compute_table_facts(table, today=date(2026, 12, 23))
        self.assertNotIn("MoM change", facts)
        self.assertIn("month to date, partial=2026-12", facts)
        uc_line = next(l for l in facts.splitlines() if l.startswith("- unique_customers:"))
        self.assertNotIn("total", uc_line)

    def test_03_complete_newest_month_matches_unchanged_format(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "total_orders", "unique_customers", "net_merchandise_sales"],
            "rows": [
                {"sales_month": "2026-10-01", "total_orders": 200, "unique_customers": 120, "net_merchandise_sales": 100000.0},
                {"sales_month": "2026-11-01", "total_orders": 300, "unique_customers": 180, "net_merchandise_sales": 150000.0},
                {"sales_month": "2026-12-01", "total_orders": 260, "unique_customers": 160, "net_merchandise_sales": 130000.0},
            ],
        }
        expected_facts = (
            "Computed facts (use these exact figures; do not recalculate extremes yourself):\n"
            "- total_orders: total=760; best month=2026-11 (300); worst month=2026-10 (200); "
            "latest=2026-12 (260); MoM change (2026-11 -> 2026-12): -40 (-13.33%).\n"
            "- unique_customers: latest=2026-12 (160); MoM change (2026-11 -> 2026-12): -20 (-11.11%).\n"
            "- net_merchandise_sales: total=$380,000.00; best month=2026-11 ($150,000.00); "
            "worst month=2026-10 ($100,000.00); latest=2026-12 ($130,000.00); "
            "MoM change (2026-11 -> 2026-12): -$20,000.00 (-13.33%)."
        )
        facts = compute_table_facts(table, today=date(2027, 1, 15))
        self.assertEqual(facts, expected_facts)
        ans = build_deterministic_lookup_answer(table, facts)
        self.assertIn("Here is the monthly_revenue_trend summary (3 rows):", ans)

        blocks = build_blocks(table, today=date(2027, 1, 15))
        metric_cards = [b for b in blocks if b["type"] == "metric"]
        self.assertEqual(metric_cards[0]["label"], "Latest Net Merchandise Sales")
        self.assertEqual(metric_cards[0]["detail"], "2026-12")
        self.assertEqual(metric_cards[1]["label"], "MoM Change")
        self.assertEqual(metric_cards[1]["detail"], "2026-11 -> 2026-12 (-$20,000.00)")
        self.assertEqual(metric_cards[3]["detail"], "3 months")

    def test_04_step_labels_deterministic_fallback_and_model(self) -> None:
        async def fallback_llm(**kwargs):
            return None, "fallback"

        async def ok_llm(**kwargs):
            return "Monthly revenue analysis.", "mocked-llm"

        with patch("backend.query.pipeline.date", _Dec23Date), patch(
            "backend.query.context.date", _Dec23Date
        ):
            # 1. Deterministic lookup
            res_det = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("manager"),
                json={"question": "Show monthly revenue"},
            )
            self.assertEqual(res_det.status_code, 200)
            det_steps = res_det.json()["steps"]
            self.assertTrue(
                any(
                    s["label"] == "Computed from data" and s["detail"] == "No model call (plain lookup)"
                    for s in det_steps
                )
            )
            self.assertFalse(any("LLM Answer" in s["label"] for s in det_steps))

            # 2. Model-down fallback (non-forecast and forecast)
            clear_all_caches()
            with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fallback_llm):
                res_fb = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers("manager"),
                    json={"question": "Analyze electronics sales"},
                )
                self.assertEqual(res_fb.status_code, 200)
                fb_steps = res_fb.json()["steps"]
                self.assertTrue(
                    any(
                        s["label"] == "Answer built from data (model unavailable)"
                        and s["detail"] == "Model did not respond"
                        for s in fb_steps
                    )
                )

                res_fc_fb = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers("manager"),
                    json={"question": "Predict electronics sales next month"},
                )
                self.assertEqual(res_fc_fb.status_code, 200)
                fc_fb_steps = res_fc_fb.json()["steps"]
                self.assertTrue(
                    any(
                        s["label"] == "Answer built from data (model unavailable)"
                        and s["detail"] == "Model did not respond"
                        for s in fc_fb_steps
                    )
                )

            # 3. Normal mocked model answer
            clear_all_caches()
            with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
                res_ok = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers("manager"),
                    json={"question": "Analyze electronics sales"},
                )
                self.assertEqual(res_ok.status_code, 200)
                ok_steps = res_ok.json()["steps"]
                self.assertTrue(any(s["label"] == "LLM Answer · mocked-llm" for s in ok_steps))
