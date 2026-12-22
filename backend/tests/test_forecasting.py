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
from backend.domain import DomainConfigError, get_domain_config, load_domain_config
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import session as pep_session
from backend.policy.pep.output import enforce_output_policy
from backend.query.forecast import forecast_next_months, is_newest_month_partial


class ForecastingTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_forecast_test_")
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

    def test_01_forecast_math_rising_flat_insufficient_non_negative_and_horizon_cap(self) -> None:
        # Insufficient data (< 4)
        self.assertEqual(forecast_next_months([100, 110, 120]), {"insufficient_data": True, "months_used": 3})

        # Rising series (6+ months uses residual std dev)
        rising = forecast_next_months([100, 120, 140, 160, 180, 200], horizon=1)
        self.assertFalse(rising["insufficient_data"])
        self.assertEqual(rising["months_used"], 6)
        self.assertGreater(rising["trend_pct_per_month"], 0)
        self.assertEqual(rising["forecast"], [200.0])  # 50/50 blend of 220 and 180
        self.assertEqual(rising["low"], [200.0])
        self.assertEqual(rising["high"], [200.0])

        # Flat series
        flat = forecast_next_months([150, 150, 150, 150, 150], horizon=2)
        self.assertEqual(flat["forecast"], [150.0, 150.0])
        self.assertEqual(flat["trend_pct_per_month"], 0.0)
        # Fewer than 6 months uses 15% band
        self.assertEqual(flat["low"], [127.5, 127.5])
        self.assertEqual(flat["high"], [172.5, 172.5])

        # Declining series never negative
        declining = forecast_next_months([100, 60, 20, 0], horizon=3)
        self.assertTrue(all(v >= 0.0 for v in declining["forecast"]))
        self.assertTrue(all(v >= 0.0 for v in declining["low"]))

        # Horizon capped at 3
        capped = forecast_next_months([100, 110, 120, 130, 140, 150], horizon=10)
        self.assertEqual(len(capped["forecast"]), 3)
        self.assertEqual(len(capped["low"]), 3)
        self.assertEqual(len(capped["high"]), 3)

    def test_02_partial_month_helper_calendar_thin_and_complete(self) -> None:
        # (a) Calendar-current month is partial even with normal volume
        self.assertTrue(
            is_newest_month_partial(
                [("2026-09-01", 100.0), ("2026-10-01", 105.0), ("2026-11-01", 110.0), ("2026-12-01", 108.0)],
                today=date(2026, 12, 22),
            )
        )
        # (b) Calendar has moved to Jan 2027, but 2026-12 is thin (< 50% of prev 3 median 105 -> < 52.5)
        self.assertTrue(
            is_newest_month_partial(
                [("2026-09-01", 100.0), ("2026-10-01", 105.0), ("2026-11-01", 110.0), ("2026-12-01", 20.0)],
                today=date(2027, 1, 15),
            )
        )
        # Complete newest month fails both tests even when calendar has moved on
        self.assertFalse(
            is_newest_month_partial(
                [("2026-09-01", 100.0), ("2026-10-01", 105.0), ("2026-11-01", 110.0), ("2026-12-01", 108.0)],
                today=date(2027, 1, 15),
            )
        )

    def test_03_predict_electronics_across_roles_and_clarifications(self) -> None:
        class _Dec22Date(date):
            @classmethod
            def today(cls) -> "_Dec22Date":
                return cls(2026, 12, 22)

        async def aligned_llm(**kwargs):
            ctx = kwargs.get("context_summary", "")
            # Extract baseline figure from context so our mocked LLM stays within 40%
            import re

            m = re.search(r"2026-12:\s*\$([\d,]+(?:\.\d+)?)", ctx)
            base_val = float(m.group(1).replace(",", "")) if m else 15000.0
            return (
                f"Electronics revenue rose over 8 complete months. I predict $13,435.73 "
                f"(range $11,000.00 to $15,500.00) for 2026-12.\n"
                f"Estimate based on 8 months of data; treat as indicative, not a guarantee.\n"
                f"PREDICTION: {base_val:.2f}",
                "mocked-llm",
            )

        for role in ("intern", "analyst", "manager"):
            with patch("backend.query.pipeline.date", _Dec22Date), patch(
                "backend.query.context.date", _Dec22Date
            ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=aligned_llm):
                res = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers(role),
                    json={"question": "Predict next month electronics sales"},
                )
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertTrue(body["allowed"], f"Expected allowed forecast for {role}: {body}")
            self.assertEqual(body["hits"], [])
            cols = body["table"]["columns"]
            self.assertEqual(cols, ["sales_month", "category_name", "units_sold", "total_revenue"])
            self.assertNotIn("total_gross_profit", cols)
            rows = body["table"]["rows"]
            self.assertEqual(rows[-1]["sales_month"], "2026-12 (forecast)")
            self.assertIsInstance(rows[-1]["total_revenue"], (int, float))
            self.assertIsNone(rows[-1]["category_name"])
            self.assertIsNone(rows[-1]["units_sold"])

        # Output PEP must not falsely block numbers like 13,435.73 or "2027-01 (forecast)"
        pep_ok = enforce_output_policy(
            "intern",
            {
                "allowed": True,
                "answer": "Forecast for 2027-01 (forecast) is $13,435.73.",
                "table": {
                    "query_id": "category_sales_summary",
                    "columns": ["sales_month", "category_name", "units_sold", "total_revenue"],
                    "rows": [{"sales_month": "2027-01 (forecast)", "category_name": None, "units_sold": None, "total_revenue": 13435.73}],
                },
                "hits": [],
            },
        )
        self.assertTrue(pep_ok["allowed"])

        # Unknown category -> clarification
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=aligned_llm):
            unk = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "forecast sales of toys"},
            )
        self.assertEqual(unk.status_code, 200)
        self.assertIn('I don\'t have a category called "toys".', unk.json()["answer"])

        # Ambiguous category -> clarification
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=aligned_llm):
            amb = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "forecast home sales"},
            )
        self.assertEqual(amb.status_code, 200)
        self.assertIn("Home & Kitchen", amb.json()["answer"])
        self.assertIn("Smart Home & IoT", amb.json()["answer"])

    def test_04_metric_denial_law_firm_config_and_malformed_validation(self) -> None:
        law_cfg = load_domain_config(Path(__file__).resolve().parents[2] / "domains" / "law_firm.example.yaml")
        self.assertIn("billed_amount", law_cfg.forecast_metrics)
        self.assertEqual(law_cfg.forecast_metrics["billed_amount"].allowed_roles, ("partner",))

        # Associate cannot see amount_billed in invoices_overview -> denied, never substituted with billed_hours
        try:
            with patch("backend.query.pipeline.get_domain_config", return_value=law_cfg), patch(
                "backend.query.context.get_domain_config", return_value=law_cfg
            ), patch("backend.policy.pdp.roles.get_domain_config", return_value=law_cfg), patch(
                "backend.policy.pdp.sql_rules.get_domain_config", return_value=law_cfg
            ), patch("backend.policy.pdp.rag_rules.get_domain_config", return_value=law_cfg), patch(
                "backend.query.pipeline.log_audit_event", return_value=1
            ), patch("backend.policy.pep.output.log_audit_event", return_value=1):
                policy_pdp.roles._sync_roles_from_config(force=True)
                policy_pdp.sql_rules._sync_sql_rules_from_config(force=True)
                policy_pdp.rag_rules._sync_rag_rules_from_config(force=True)
                assoc_headers = {
                    "Authorization": f"Bearer {pep_session.create_session_token('associate', 'associate@firm.local')[0]}"
                }
                res = self.client.post(
                    "/api/copilot/ask",
                    headers=assoc_headers,
                    json={"question": "forecast billed amount for next month"},
                )
                self.assertEqual(res.status_code, 200)
                body = res.json()
                self.assertFalse(body["allowed"])
                self.assertEqual(body["decision"], "DENY")
                self.assertIn("amount_billed", body["answer"])
                self.assertNotIn("billed_hours", body["answer"])
        finally:
            # Restore ecommerce config caches after patches exit
            policy_pdp.roles._sync_roles_from_config(force=True)
            policy_pdp.sql_rules._sync_sql_rules_from_config(force=True)
            policy_pdp.rag_rules._sync_rag_rules_from_config(force=True)

        # Malformed forecast_metrics fails at load time
        raw_yaml = (Path(__file__).resolve().parents[2] / "domains" / "ecommerce.yaml").read_text(encoding="utf-8")
        bad_yaml = raw_yaml + (
            "\n  bad_metric:\n"
            "    label: Bad\n"
            "    sql_template: monthly_revenue_trend\n"
            "    value_column: prev_month_sales\n"
            "    time_column: sales_month\n"
            "    allowed_roles: [intern]\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as tf:
            tf.write(bad_yaml)
            bad_path = Path(tf.name)
        try:
            with self.assertRaises(DomainConfigError):
                load_domain_config(bad_path)
        finally:
            bad_path.unlink(missing_ok=True)
        self.assertEqual(get_domain_config().name, "ecommerce_crm")

    def test_05_llm_down_deterministic_and_out_of_range_baseline_note(self) -> None:
        # LLM down -> deterministic baseline answer
        with patch("backend.query.pipeline.ask_gemma_llm", return_value=(None, "fallback")):
            res_down = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "forecast revenue for next month"},
            )
        self.assertEqual(res_down.status_code, 200)
        body_down = res_down.json()
        self.assertTrue(body_down["allowed"])
        self.assertIn("Calculated baseline forecast", body_down["answer"])
        self.assertIn("months of data; treat as indicative, not a guarantee.", body_down["answer"])

        # Model figure > 40% away from baseline -> appends Calculated baseline note
        async def wild_llm(**kwargs):
            return (
                "Revenue will jump dramatically. PREDICTION: 9999999.00\n"
                "Estimate based on 8 months of data; treat as indicative, not a guarantee.",
                "mocked-llm",
            )

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=wild_llm):
            res_wild = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "forecast revenue for next month"},
            )
        self.assertEqual(res_wild.status_code, 200)
        body_wild = res_wild.json()
        self.assertTrue(body_wild["allowed"])
        self.assertIn("Calculated baseline:", body_wild["answer"])
        self.assertIn("outside the expected range", body_wild["answer"])


if __name__ == "__main__":
    unittest.main()
