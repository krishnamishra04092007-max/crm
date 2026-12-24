from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pymupdf
from fastapi.testclient import TestClient

from backend.db import client as db_client
from backend.ingestion.pdf_pipeline import ingest_pdf
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import enforce_output_policy, session as pep_session
from backend.query.cache import ANSWER_CACHE, clear_all_caches
from backend.query.pipeline import _build_answer_cache_key
from backend.vectorstore.sqlite_store import clear_embedding_cache, ensure_rag_indexes


def _make_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 80), "Intern A Private Policy", fontsize=18)
    page.insert_text(
        (50, 120),
        "Special clause zebralamp42 states the internal discount cap is 15 percent.",
        fontsize=11,
    )
    data = doc.tobytes()
    doc.close()
    return data


def _fake_embed_sync(texts: list[str]) -> np.ndarray:
    vecs = np.zeros((len(texts), 768), dtype=np.float32)
    for i, t in enumerate(texts):
        vecs[i, (sum(ord(c) for c in t) % 768)] = 1.0
    return vecs


async def _fake_embed_async(texts: list[str]) -> np.ndarray:
    return _fake_embed_sync(texts)


class PdfAclCacheSecurityTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_pdf_acl_cache_")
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
        shutil.copy2(db_client.DB_PATH, self._tmp_db)
        db_client._INITIALIZED_PATH = None
        clear_embedding_cache()
        clear_all_caches()
        ensure_rag_indexes()

    def _auth_headers(self, role: str, op_id: str) -> dict[str, str]:
        token, _ = pep_session.create_session_token(role, op_id)
        return {"Authorization": f"Bearer {token}"}

    def test_01_intern_b_does_not_receive_intern_a_cached_upload_or_existence_leak(self) -> None:
        pdf_bytes = _make_pdf_bytes()
        with patch("backend.vectorstore.sqlite_store.embed_texts_sync", side_effect=_fake_embed_sync):
            rep = ingest_pdf(pdf_bytes, "secret_intern_a.pdf", role="intern", operator_id="intern_A@test")
        self.assertEqual(rep["status"], "ready")

        async def ok_llm(**kwargs):
            ctx = kwargs.get("context_summary", "")
            if "zebralamp42" in ctx:
                return "Based on the document, the internal discount cap is 15%.", "mocked-llm"
            return "No matching uploaded policy found.", "mocked-llm"

        q = "What does zebralamp42 say about the discount cap?"
        with patch.dict(os.environ, {"CACHE_ENABLED": "true"}), patch(
            "backend.vectorstore.sqlite_store.embed_texts_async", side_effect=_fake_embed_async
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            # 1. Intern A asks -> answered from upload with citations, NOT cached
            res_a = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern", "intern_A@test"),
                json={"question": q},
            )
            self.assertEqual(res_a.status_code, 200)
            body_a = res_a.json()
            self.assertTrue(body_a["allowed"])
            self.assertIn("citations", body_a["provenance"])
            self.assertEqual(body_a["provenance"]["citations"][0]["filename"], "secret_intern_a.pdf")
            self.assertEqual(len(ANSWER_CACHE), 0)

            # 2. Intern B asks via /ask -> normal ALLOW without A's doc, no 'upload:' or filename
            res_b = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern", "intern_B@test"),
                json={"question": q},
            )
            self.assertEqual(res_b.status_code, 200)
            body_b = res_b.json()
            self.assertTrue(body_b["allowed"])
            self.assertEqual(body_b["decision"], "ALLOW")
            self.assertNotIn("citations", body_b["provenance"])
            raw_b = json.dumps(body_b)
            self.assertNotIn("upload:", raw_b)
            self.assertNotIn("secret_intern_a.pdf", raw_b)

            # 3. Intern B asks via /ask-stream -> meta and answer have no 'upload:' or filename
            res_b_stream = self.client.post(
                "/api/copilot/ask-stream",
                headers=self._auth_headers("intern", "intern_B@test"),
                json={"question": q},
            )
            self.assertEqual(res_b_stream.status_code, 200)
            events = [json.loads(line) for line in res_b_stream.text.strip().splitlines() if line.strip()]
            self.assertEqual([e["event"] for e in events], ["meta", "answer", "done"])
            raw_stream = json.dumps(events)
            self.assertNotIn("upload:", raw_stream)
            self.assertNotIn("secret_intern_a.pdf", raw_stream)

    def test_02_poisoned_cache_entry_with_acl_hits_is_missed_and_evicted(self) -> None:
        q = "Tell me about BaristaPro Espresso Machine"
        key = _build_answer_cache_key("intern", q, None, 3)
        ANSWER_CACHE.set(
            key,
            {
                "allowed": True,
                "decision": "ALLOW",
                "role": "intern",
                "resource": "rag_chunks:intern_scope",
                "reason": "poisoned",
                "answer": "Leaked answer",
                "steps": [],
                "table": None,
                "hits": [
                    {
                        "chunk_id": 9999,
                        "doc_key": "upload:deadbeef",
                        "doc_type": "uploaded_pdf",
                        "source_table": "uploaded_documents",
                        "acl_roles": "manager",
                        "owner_operator_id": "intern_A@test",
                        "content": "secret",
                    }
                ],
                "allowed_doc_types": ["product", "uploaded_pdf"],
                "models": {"embed": "mock", "llm": "mock"},
            },
        )
        self.assertIsNotNone(ANSWER_CACHE.get(key))

        async def ok_llm(**kwargs):
            return "Fresh BaristaPro summary.", "mocked-llm"

        with patch.dict(os.environ, {"CACHE_ENABLED": "true"}), patch(
            "backend.vectorstore.sqlite_store.embed_texts_async", side_effect=_fake_embed_async
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=ok_llm):
            res = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern", "intern_B@test"),
                json={"question": q},
            )
        body = res.json()
        self.assertTrue(body["allowed"])
        self.assertEqual(body["answer"], "Fresh BaristaPro summary.")
        self.assertNotIn("upload:deadbeef", json.dumps(body))

    def test_03_non_acl_answer_still_caches_and_acl_deny_hides_doc_key_from_response(self) -> None:
        # Non-ACL answer still caches
        async def counting_llm(**kwargs):
            return "Public BaristaPro summary.", "mocked-llm"

        with patch.dict(os.environ, {"CACHE_ENABLED": "true"}), patch(
            "backend.vectorstore.sqlite_store.embed_texts_async", side_effect=_fake_embed_async
        ), patch("backend.query.pipeline.ask_gemma_llm", side_effect=counting_llm):
            r1 = self.client.post(
                "/api/copilot/ask",
                headers=self._auth_headers("intern", policy_pdp.DEMO_CREDENTIALS["intern"]["display_id"]),
                json={"question": "Tell me about BaristaPro Espresso Machine"},
            )
            self.assertTrue(r1.json()["allowed"])
            self.assertEqual(len(ANSWER_CACHE), 1)

        # ACL deny reason in response payload has no doc_key, while audit_logs row does
        blocked = enforce_output_policy(
            "intern",
            {
                "allowed": True,
                "decision": "ALLOW",
                "answer": "Some answer",
                "steps": [],
                "table": None,
                "hits": [
                    {
                        "doc_key": "upload:secret999",
                        "doc_type": "uploaded_pdf",
                        "source_table": "uploaded_documents",
                        "acl_roles": "manager",
                        "owner_operator_id": "intern_A@test",
                        "content": "clean text",
                    }
                ],
            },
            operator_id="intern_B@test",
            action="rag_ask",
        )
        self.assertFalse(blocked["allowed"])
        self.assertEqual(blocked["decision"], "DENY")
        self.assertNotIn("upload:secret999", blocked["reason"])
        self.assertNotIn("upload:secret999", blocked["answer"])
        self.assertIn("not permitted to see", blocked["reason"])

        conn = db_client.get_connection()
        try:
            row = conn.execute(
                "SELECT reason FROM audit_logs WHERE audit_id = ?",
                (blocked["audit_id"],),
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertIn("upload:secret999", str(row["reason"]))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
