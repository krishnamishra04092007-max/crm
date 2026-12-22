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
from backend.query.cache import ANSWER_CACHE, clear_all_caches
from backend.query.grounding import check_number_grounding


class NumberGroundingTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_grounding_test_")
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

    def test_01_pass_rounded_suffixes_percentages_and_ignored_harmless(self) -> None:
        table = {
            "query_id": "monthly_revenue_trend",
            "columns": ["sales_month", "net_merchandise_sales", "total_orders"],
            "rows": [
                {"sales_month": "2026-10-01", "net_merchandise_sales": 31500.0, "total_orders": 65},
                {"sales_month": "2026-11-01", "net_merchandise_sales": 45000.0, "total_orders": 90},
            ],
        }
        facts = (
            "Computed facts:\n"
            "- net_merchandise_sales: total=$76,500.00; best month=2026-11 ($45,000.00); "
            "MoM change (2026-10 -> 2026-11): +$13,500.00 (+42.86%)."
        )
        ans = (
            "1. In Nov 2026 (2026-11) and December 22, our top 3 takeaways show "
            "October revenue of $31.5K and November peak of $45,000 (1st place, +42.9% MoM).\n"
            "2) Overall across 2 months we had 90 orders in the 2nd month."
        )
        res = check_number_grounding(ans, table, facts)
        self.assertTrue(res.ok, f"Expected pass, got ungrounded: {res.ungrounded}")
        self.assertEqual(res.ungrounded, [])

    def test_02_fail_invented_number_replaced_and_not_cached(self) -> None:
        async def hallucinating_llm(**kwargs):
            return "Monthly revenue reached $99,999,999.00 in a massive surge.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=hallucinating_llm):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["allowed"])
        self.assertNotIn("99,999,999", body["answer"])
        self.assertIn("Monthly Revenue Trend summary", body["answer"])
        self.assertEqual(body["provenance"]["number_check"], "replaced")
        num_steps = [s for s in body["steps"] if s["label"] == "Number check"]
        self.assertEqual(len(num_steps), 1)
        self.assertEqual(num_steps[0]["status"], "replaced")
        self.assertEqual(len(ANSWER_CACHE), 0)

        # Verify intern provenance never exposes restricted columns
        self.assertNotIn("unit_cost", body["provenance"]["columns"])
        self.assertNotIn("base_margin", body["provenance"]["columns"])

    def test_03_forecast_within_40pct_passes_and_invented_non_forecast_fails(self) -> None:
        class _Jan15Date(date):
            @classmethod
            def today(cls) -> "_Jan15Date":
                return cls(2027, 1, 15)

        async def good_fc_llm(**kwargs):
            import re
            ctx = kwargs.get("context_summary", "")
            m = re.search(r"-\s*\d{4}-\d{2}:\s*\$?([\d,]+(?:\.\d+)?)", ctx)
            base_val = float(m.group(1).replace(",", "")) if m else 10000.0
            within_40 = round(base_val * 1.15, 2)
            return (
                f"We project ${within_40:,.2f} next month.\n"
                "Estimate based on 12 months of data; treat as indicative, not a guarantee.\n"
                f"PREDICTION: {within_40:.2f}",
                "mocked-llm",
            )

        with patch("backend.query.pipeline.date", _Jan15Date), patch(
            "backend.query.context.date", _Jan15Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=good_fc_llm):
            res_ok = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Predict next month revenue"},
            )
        self.assertEqual(res_ok.status_code, 200)
        body_ok = res_ok.json()
        self.assertEqual(body_ok["provenance"]["number_check"], "passed")
        self.assertNotIn("Calculated baseline forecast", body_ok["answer"])

        # Invented non-forecast number (way outside 40% and not in data) -> replaced
        async def bad_fc_llm(**kwargs):
            import re
            ctx = kwargs.get("context_summary", "")
            m = re.search(r"-\s*\d{4}-\d{2}:\s*\$?([\d,]+(?:\.\d+)?)", ctx)
            base_val = float(m.group(1).replace(",", "")) if m else 10000.0
            return (
                f"Last year we saw $88,888,888 in side deals, so we predict ${base_val:,.2f}.\n"
                "Estimate based on 12 months of data; treat as indicative, not a guarantee.\n"
                f"PREDICTION: {base_val:.2f}",
                "mocked-llm",
            )

        with patch("backend.query.pipeline.date", _Jan15Date), patch(
            "backend.query.context.date", _Jan15Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=bad_fc_llm):
            res_bad = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Predict next month revenue"},
            )
        self.assertEqual(res_bad.status_code, 200)
        body_bad = res_bad.json()
        self.assertEqual(body_bad["provenance"]["number_check"], "replaced")
        self.assertIn("Calculated baseline forecast", body_bad["answer"])
        self.assertNotIn("88,888,888", body_bad["answer"])

    def test_04_warn_and_off_modes_and_skipped_paths(self) -> None:
        async def hallucinating_llm(**kwargs):
            return "Revenue hit $77,777,777.00.", "mocked-llm"

        with patch.dict(os.environ, {"NUMBER_CHECK_MODE": "warn"}), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=hallucinating_llm
        ):
            res_warn = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        body_warn = res_warn.json()
        self.assertIn("77,777,777", body_warn["answer"])
        self.assertIn("Note: some figures could not be verified against the data.", body_warn["answer"])

        with patch.dict(os.environ, {"NUMBER_CHECK_MODE": "off"}), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=hallucinating_llm
        ):
            res_off = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        body_off = res_off.json()
        self.assertIn("77,777,777", body_off["answer"])
        self.assertEqual(body_off["provenance"]["number_check"], "skipped")
        self.assertFalse(any(s["label"] == "Number check" for s in body_off["steps"]))

        # Skipped for deterministic-lookup
        res_det = self.client.post(
            "/api/copilot/ask",
            headers=self._auth_headers("intern"),
            json={"question": "Show monthly revenue"},
        )
        body_det = res_det.json()
        self.assertEqual(body_det["models"]["llm"], "deterministic-lookup")
        self.assertEqual(body_det["provenance"]["number_check"], "skipped")
        self.assertFalse(any(s["label"] == "Number check" for s in body_det["steps"]))

        # Skipped for offline fallback
        async def offline_llm(**kwargs):
            return None, "fallback"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=offline_llm):
            res_fb = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        body_fb = res_fb.json()
        self.assertEqual(body_fb["models"]["llm"], "fallback")
        self.assertEqual(body_fb["provenance"]["number_check"], "skipped")
        self.assertFalse(any(s["label"] == "Number check" for s in body_fb["steps"]))

    def test_05_ask_and_ask_stream_agree_on_number_check(self) -> None:
        async def hallucinating_llm(**kwargs):
            return "Revenue hit $66,666,666.00.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=hallucinating_llm):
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
        events = [json.loads(line) for line in res_stream.text.strip().splitlines() if line.strip()]
        self.assertEqual([e["event"] for e in events], ["meta", "answer", "done"])
        self.assertEqual(events[0]["provenance"]["query_id"], body_ask["provenance"]["query_id"])
        self.assertEqual(events[1]["provenance"]["number_check"], body_ask["provenance"]["number_check"])
        self.assertEqual(events[1]["provenance"]["number_check"], "replaced")
        self.assertEqual(events[1]["text"], body_ask["answer"])


if __name__ == "__main__":
    unittest.main()
