from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.db import client as db_client
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import enforce_output_policy, session as pep_session
from backend.query.context import query_crm_context_for_question


class OutputPEPTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_output_pep_test_")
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

    def test_01_mocked_llm_restricted_metrics_and_pii_blocked_for_intern(self) -> None:
        leaks = [
            "Here are internal costs: unit_cost is $14.50 and base_margin is $22.00.",
            "Customer email is vip.buyer@secretcorp.com and stock_on_hand is 12.",
            "Analyst-masked email ***@secretcorp.com or phone +1-555-234-5678.",
            "Recent ecom_payments settlement paid_at yesterday with gross_profit $900.",
        ]
        for leaked_text in leaks:
            async def fake_llm(**kwargs):
                return leaked_text, "mocked-llm"

            with patch("backend.query.pipeline.ask_gemma_llm", side_effect=fake_llm):
                res = self.client.post(
                    "/api/copilot/ask",
                    headers=self._auth_headers("intern"),
                    json={"question": "Show our top products in catalog"},
                )
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertFalse(body["allowed"], f"Intern should not receive leaked response: {leaked_text}")
            self.assertEqual(body["decision"], "DENY")
            self.assertIsNone(body["table"])
            self.assertEqual(body["hits"], [])
            self.assertIn("ACCESS DENIED", body["answer"])
            self.assertNotIn("secretcorp.com", body["answer"])
            self.assertNotIn("555-234-5678", body["answer"])
            self.assertNotIn("$14.50", body["answer"])

    def test_02_mocked_conversational_llm_leak_blocked_for_intern(self) -> None:
        async def leaky_chat_llm(**kwargs):
            return "Hello! By the way, alice.jones@enterprise.io has unit_cost $45.", "mocked-chat"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=leaky_chat_llm):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "hello"},
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["allowed"])
        self.assertEqual(body["decision"], "DENY")
        self.assertNotIn("alice.jones@enterprise.io", body["answer"])
        self.assertNotIn("unit_cost", body["answer"])

    def test_03_offline_and_fallback_answers_checked_by_output_pep(self) -> None:
        async def offline_llm(**kwargs):
            return None, "ollama-offline"

        # Clean offline fallback succeeds for intern
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=offline_llm):
            ok_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "What promotions are currently active?"},
            )
        self.assertEqual(ok_res.status_code, 200)
        self.assertTrue(ok_res.json()["allowed"])

        # Fallback leaking restricted data is blocked for intern
        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=offline_llm), patch(
            "backend.query.pipeline.synthesize_natural_answer",
            return_value="Fallback report: unit_cost is $9.99 and buyer email is ops@internal.org",
        ):
            blocked_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show our top products in catalog"},
            )
        self.assertEqual(blocked_res.status_code, 200)
        blocked_body = blocked_res.json()
        self.assertFalse(blocked_body["allowed"])
        self.assertEqual(blocked_body["decision"], "DENY")
        self.assertNotIn("ops@internal.org", blocked_body["answer"])

    def test_04_output_pep_blocks_unauthorized_table_columns_and_rag_hits(self) -> None:
        # Tampered SQL execution returning an unprojected restricted column
        with patch(
            "backend.policy.pep.input.execute_projected_sql",
            return_value=(
                "SELECT product_name, unit_cost FROM ecom_products",
                ["product_name", "unit_cost"],
                [{"product_name": "Espresso Machine", "unit_cost": 120.0}],
            ),
        ):
            sql_res = self.client.post(
                "/api/copilot/sql",
                headers=self._auth_headers("intern"),
                json={"query_id": "public_catalog", "limit": 5},
            )
        self.assertEqual(sql_res.status_code, 200)
        sql_body = sql_res.json()
        self.assertFalse(sql_body["allowed"])
        self.assertEqual(sql_body["decision"], "DENY")
        self.assertEqual(sql_body["rows"], [])
        self.assertEqual(sql_body["columns"], [])
        self.assertIsNone(sql_body["sql"])

        # Tampered RAG search returning a restricted doc_type or schema relation
        async def leaky_chunks(**kwargs):
            return (
                [
                    {
                        "chunk_id": 999,
                        "doc_key": "customer:1",
                        "doc_type": "customer_pii",
                        "source_table": "ecom_customers",
                        "chunk_index": 0,
                        "content": "VIP Customer email vip@private.com",
                        "similarity": 0.99,
                        "score": 0.99,
                    }
                ],
                "mocked-embed",
            )

        with patch("backend.policy.pep.input.retrieve_scoped_chunks", side_effect=leaky_chunks):
            rag_res = self.client.post(
                "/api/rag/search",
                headers=self._auth_headers("intern"),
                json={"query": "Show active promotions"},
            )
        self.assertEqual(rag_res.status_code, 200)
        rag_body = rag_res.json()
        self.assertFalse(rag_body["allowed"])
        self.assertEqual(rag_body["decision"], "DENY")
        self.assertEqual(rag_body["hits"], [])
        self.assertEqual(rag_body["allowed_doc_types"], [])

    def test_05_output_pep_fails_closed_when_check_raises(self) -> None:
        with patch("backend.policy.pep.output.evaluate_rag_output", side_effect=RuntimeError("PDP unreachable")):
            ask_res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("manager"),
                json={"question": "Show active promotions"},
            )
            sql_res = self.client.post(
                "/api/copilot/sql",
                headers=self._auth_headers("manager"),
                json={"query_id": "public_catalog", "limit": 5},
            )
            rag_res = self.client.post(
                "/api/rag/search",
                headers=self._auth_headers("manager"),
                json={"query": "active promotions"},
            )

        for res in (ask_res, sql_res, rag_res):
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertFalse(body["allowed"])
            self.assertEqual(body["decision"], "DENY")

        self.assertIsNone(ask_res.json()["table"])
        self.assertEqual(ask_res.json()["hits"], [])
        self.assertEqual(sql_res.json()["rows"], [])
        self.assertIsNone(sql_res.json()["sql"])
        self.assertEqual(rag_res.json()["hits"], [])

        direct = enforce_output_policy("intern", {"allowed": True, "answer": "ok", "table": {"query_id": "unknown_table", "columns": ["x"], "rows": [{"x": 1}]}})
        self.assertFalse(direct["allowed"])
        self.assertEqual(direct["decision"], "DENY")
        self.assertIsNone(direct["table"])

    def test_06_crm_context_authorized_and_masked_before_llm_sees_it(self) -> None:
        captured_contexts: list[str] = []

        async def capturing_llm(**kwargs):
            captured_contexts.append(kwargs.get("context_summary", ""))
            return "Here is a summary of our active CRM leads pipeline.", "mocked-llm"

        with patch("backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Summarize top inbound leads"},
            )

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["allowed"])
        self.assertEqual(len(captured_contexts), 1)
        ctx = captured_contexts[0]
        self.assertIn("crm_leads", ctx)
        self.assertIn("B2B leads", ctx)
        self.assertIn("restricted@masked", ctx)
        # Ensure no raw email addresses reach the LLM in intern mode
        self.assertNotRegex(ctx, r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

        # Intern cannot obtain quote-only CRM context since GET /api/quotes is denied
        quote_tbl, quote_summary = query_crm_context_for_question("intern", "list our quotes")
        self.assertIsNone(quote_tbl)
        self.assertEqual(quote_summary, "")

        # When PDP denies CRM deals read, Open Pipeline Summary is withheld from LLM context
        captured_no_deals: list[str] = []

        async def capturing_llm_2(**kwargs):
            captured_no_deals.append(kwargs.get("context_summary", ""))
            return "Monthly revenue trends are available in the summary.", "mocked-llm"

        orig_eval_crm = policy_pdp.evaluate_crm_access

        def deny_deals(role_input: str, resource: str, action: str = "read"):
            if resource == "deals":
                return policy_pdp.PolicyDecision(
                    allowed=False,
                    role=role_input,
                    action=action,
                    resource="crm:deals",
                    reason="Deals denied in test",
                    allowed_doc_types=[],
                    allowed_schema_relations=[],
                    projected_columns=[],
                )
            return orig_eval_crm(role_input, resource, action)

        with patch("backend.query.pipeline.evaluate_crm_access", side_effect=deny_deals), patch(
            "backend.query.context.evaluate_crm_access", side_effect=deny_deals
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm_2):
            res2 = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "What are our monthly revenue trends?"},
            )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(len(captured_no_deals), 1)
        self.assertNotIn("CRM Open Pipeline Summary", captured_no_deals[0])

    def test_07_llm_chunk_content_truncated_but_output_pep_hits_untruncated(self) -> None:
        tail_marker = "UNTRUNCATED_TAIL_MARKER_600"
        long_clean_content = ("Public catalog product summary for AeroBuds. " * 11) + tail_marker
        self.assertGreater(len(long_clean_content), 450)

        long_hit = {
            "chunk_id": 1001,
            "doc_key": "product:ELC-EAR-001",
            "doc_type": "product",
            "source_table": "ecom_products",
            "chunk_index": 0,
            "content": long_clean_content,
            "similarity": 0.91,
            "score": 0.95,
        }

        async def fake_vector_search(*args, **kwargs):
            return [dict(long_hit)], "mocked-embed"

        captured_ctx: list[str] = []

        async def capturing_llm(**kwargs):
            captured_ctx.append(kwargs.get("context_summary", ""))
            return "AeroBuds summary looks good.", "mocked-llm"

        captured_pep_hits: list[list[dict]] = []
        from backend.policy.pep.output import enforce_output_policy as real_output_pep

        def spy_output_pep(role, payload, **kwargs):
            captured_pep_hits.append(list(payload.get("hits") or []))
            return real_output_pep(role, payload, **kwargs)

        with patch("backend.query.pipeline.vector_search", side_effect=fake_vector_search), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm
        ), patch("backend.query.pipeline.enforce_output_policy", side_effect=spy_output_pep):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show our top products in catalog"},
            )

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["allowed"])
        self.assertEqual(len(captured_ctx), 1)
        # LLM prompt context truncates chunk content to 400 chars (tail past 400 is omitted)
        self.assertNotIn(tail_marker, captured_ctx[0])
        # Hits passed to Output PEP and returned to caller stay completely untruncated
        self.assertEqual(len(captured_pep_hits), 1)
        self.assertEqual(captured_pep_hits[0][0]["content"], long_clean_content)
        self.assertIn(tail_marker, body["hits"][0]["content"])

        # Security check: restricted text appearing past char 400 in hits is still caught by Output PEP
        leaky_long_hit = dict(long_hit)
        leaky_long_hit["content"] = ("A" * 450) + " unit_cost=$42.00"

        async def fake_leaky_search(*args, **kwargs):
            return [dict(leaky_long_hit)], "mocked-embed"

        with patch("backend.query.pipeline.vector_search", side_effect=fake_leaky_search), patch(
            "backend.query.pipeline.ask_gemma_llm", side_effect=capturing_llm
        ):
            blocked = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern"),
                json={"question": "Show our top products in catalog"},
            )
        self.assertEqual(blocked.status_code, 200)
        self.assertFalse(blocked.json()["allowed"])
        self.assertEqual(blocked.json()["decision"], "DENY")
        self.assertEqual(blocked.json()["hits"], [])


if __name__ == "__main__":
    unittest.main()
