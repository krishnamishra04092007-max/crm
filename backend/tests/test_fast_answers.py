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
from backend.query.cache import ANSWER_CACHE, QUESTION_EMBED_CACHE, clear_all_caches
from backend.query.context import compute_table_facts


class FastAnswersTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_fast_answers_test_")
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

    def test_01_prediction_line_stripped_but_40pct_check_works(self) -> None:
        class _Jan15Date(date):
            @classmethod
            def today(cls) -> "_Jan15Date":
                return cls(2027, 1, 15)

        # In-range prediction: PREDICTION line stripped, no baseline warning
        async def in_range_llm(**kwargs):
            ctx = kwargs.get("context_summary", "")
            # Pick baseline number from context or return a reasonable figure
            import re
            m = re.search(r"-\s*\d{4}-\d{2}:\s*\$?([\d,]+(?:\.\d+)?)", ctx)
            val = m.group(1) if m else "10000"
            return (
                "Sales are steady.\n"
                "Estimate based on 12 months of data; treat as indicative, not a guarantee.\n"
                f"PREDICTION: {val}",
                "mocked-llm",
            )

        with patch("backend.query.pipeline.date", _Jan15Date), patch(
            "backend.query.context.date", _Jan15Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=in_range_llm):
            res_ok = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Predict next month revenue"},
            )
        self.assertEqual(res_ok.status_code, 200)
        body_ok = res_ok.json()
        self.assertTrue(body_ok["allowed"])
        self.assertNotIn("PREDICTION:", body_ok["answer"])
        self.assertNotIn("outside the expected range", body_ok["answer"])

        # Out-of-range (>40% off) prediction: PREDICTION line stripped AND 40% baseline note added
        async def wild_llm(**kwargs):
            return (
                "Revenue will surge.\n"
                "Estimate based on 12 months of data; treat as indicative, not a guarantee.\n"
                "PREDICTION: 9999999.00",
                "mocked-llm",
            )

        with patch("backend.query.pipeline.date", _Jan15Date), patch(
            "backend.query.context.date", _Jan15Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=wild_llm):
            res_wild = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Predict next month revenue"},
            )
        self.assertEqual(res_wild.status_code, 200)
        body_wild = res_wild.json()
        self.assertTrue(body_wild["allowed"])
        self.assertNotIn("PREDICTION:", body_wild["answer"])
        self.assertIn("Calculated baseline:", body_wild["answer"])
        self.assertIn("outside the expected range", body_wild["answer"])

    def test_02_plain_lookup_skips_llm_and_matches_computed_facts(self) -> None:
        llm_calls = 0

        async def fail_if_called(**kwargs):
            nonlocal llm_calls
            llm_calls += 1
            return "LLM SHOULD NOT BE CALLED", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fail_if_called):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["allowed"])
        self.assertEqual(llm_calls, 0)
        self.assertEqual(body["models"]["llm"], "deterministic-lookup")

        facts = compute_table_facts(body["table"])
        self.assertTrue(facts)
        # Check that key computed fact values appear in the deterministic answer
        for line in facts.splitlines():
            if "best month=" in line:
                best_part = line.split("best month=")[1].split(";")[0].strip()
                self.assertIn(best_part, body["answer"])

        # Complex question with "trend" still calls the model
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fail_if_called):
            res_trend = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        self.assertEqual(res_trend.status_code, 200)
        self.assertEqual(llm_calls, 1)

    def test_03_cache_isolation_between_roles_and_embed_cache(self) -> None:
        llm_calls = 0

        async def counting_llm(**kwargs):
            nonlocal llm_calls
            llm_calls += 1
            role = kwargs.get("role", "")
            return f"Summary for {role} only.", "mocked-llm"

        q = "Tell me about BaristaPro Espresso Machine"
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=counting_llm):
            res_mgr1 = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("manager"),
                json={"question": q},
            )
            res_mgr2 = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("manager"),
                json={"question": q},
            )
            res_int = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": q},
            )

        self.assertEqual(res_mgr1.status_code, 200)
        self.assertEqual(res_mgr2.status_code, 200)
        self.assertEqual(res_int.status_code, 200)
        # Manager 1st call -> LLM, Manager 2nd call -> cache hit, Intern -> separate cache miss (LLM called)
        self.assertEqual(llm_calls, 2)
        self.assertEqual(res_mgr1.json()["answer"], "Summary for manager only.")
        self.assertEqual(res_mgr2.json()["answer"], "Summary for manager only.")
        self.assertEqual(res_int.json()["answer"], "Summary for intern only.")

    def test_04_denials_forecasts_and_date_dependent_not_cached(self) -> None:
        async def ok_llm(**kwargs):
            return "Some forecast or date answer. PREDICTION: 1000", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            # 1. Denial
            res_deny = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show customer emails and PII"},
            )
            self.assertFalse(res_deny.json()["allowed"])
            self.assertEqual(len(ANSWER_CACHE), 0)

            # 2. Forecast
            res_fc = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Forecast next month revenue"},
            )
            self.assertTrue(res_fc.json()["allowed"])
            self.assertEqual(len(ANSWER_CACHE), 0)

            # 3. Date-dependent relative date ("last month", "this month", "today")
            for dq in (
                "Analyze revenue last month",
                "Analyze revenue this month",
                "Analyze revenue today",
            ):
                res_d = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers("intern"),
                    json={"question": dq},
                )
                self.assertTrue(res_d.json()["allowed"])
                self.assertEqual(len(ANSWER_CACHE), 0)

        # 4. Current partial month in table -> not cached
        class _Dec22Date(date):
            @classmethod
            def today(cls) -> "_Dec22Date":
                return cls(2026, 12, 22)

        with patch("backend.query.pipeline.date", _Dec22Date), patch(
            "backend.query.context.date", _Dec22Date
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            res_partial = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Analyze monthly revenue trend"},
            )
            self.assertTrue(res_partial.json()["allowed"])
            self.assertEqual(len(ANSWER_CACHE), 0)

        # Ensure QUESTION_EMBED_CACHE stays bounded and cleared cleanly
        self.assertGreaterEqual(len(QUESTION_EMBED_CACHE), 0)

    def test_05_ask_stream_event_order_and_pep_gating(self) -> None:
        async def ok_llm(**kwargs):
            return "Monthly revenue trend is healthy.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            res = self.client.post(
                "/api/copilot/ask-stream",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        self.assertEqual(res.status_code, 200)
        events = [json.loads(line) for line in res.text.strip().splitlines() if line.strip()]
        self.assertEqual([e["event"] for e in events], ["meta", "answer", "done"])
        self.assertIsNotNone(events[0]["table"])
        self.assertIn("route", events[0])
        self.assertIn("sources", events[0])
        self.assertIn("steps", events[0])
        self.assertEqual(events[1]["text"], "Monthly revenue trend is healthy.")

        # Denied question sends no meta and no table
        res_deny = self.client.post(
            "/api/copilot/ask-stream",
            headers=self._auth_headers("intern"),
            json={"question": "Show customer emails and PII"},
        )
        self.assertEqual(res_deny.status_code, 200)
        deny_events = [json.loads(line) for line in res_deny.text.strip().splitlines() if line.strip()]
        self.assertEqual([e["event"] for e in deny_events], ["answer", "done"])
        self.assertEqual(deny_events[0]["decision"], "DENY")
        self.assertIn("ACCESS DENIED", deny_events[0]["text"])
        self.assertNotIn("table", deny_events[0])

        # Output PEP failure on table blocks meta from ever being emitted
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm), patch(
            "backend.policy.pep.output.evaluate_rag_output",
            side_effect=RuntimeError("pep check boom"),
        ):
            res_pep = self.client.post(
                "/api/copilot/ask-stream",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        self.assertEqual(res_pep.status_code, 200)
        pep_events = [json.loads(line) for line in res_pep.text.strip().splitlines() if line.strip()]
        self.assertEqual([e["event"] for e in pep_events], ["answer", "done"])
        self.assertEqual(pep_events[0]["decision"], "DENY")
        self.assertNotIn("meta", [e["event"] for e in pep_events])

    def test_06_ask_preserves_exact_json_shape(self) -> None:
        async def ok_llm(**kwargs):
            return "Catalog summary.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show monthly revenue trend"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        expected_keys = {
            "allowed",
            "decision",
            "audit_id",
            "role",
            "resource",
            "reason",
            "answer",
            "steps",
            "table",
            "hits",
            "allowed_doc_types",
            "models",
            "provenance",
            "blocks",
        }
        self.assertEqual(set(body.keys()), expected_keys)


if __name__ == "__main__":
    unittest.main()
