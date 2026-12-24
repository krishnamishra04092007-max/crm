from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from backend.db import client as db_client
from backend.ingestion.chunker import chunk_documents, chunk_text, compute_content_hash
from backend.ingestion.loader import extract_corpus_documents
from backend.ingestion.pipeline import run_ingestion
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import enforce_ingestion_documents, session as pep_session


class IngestionPipelineTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_ingest_test_")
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
        self.client.cookies.clear()

    def _auth_headers(self, role: str) -> dict[str, str]:
        token, _ = pep_session.create_session_token(role, policy_pdp.DEMO_CREDENTIALS[role]["display_id"])
        return {"Authorization": f"Bearer {token}"}

    def test_01_chunk_text_deterministic_and_overlapping(self) -> None:
        short = "Product AeroBuds Wireless Earbuds. Price: $79.99."
        self.assertEqual(chunk_text(short, chunk_size=750, overlap=100), [short])

        long_text = " ".join(f"Sentence number {i} documents catalog specifications." for i in range(40))
        chunks_a = chunk_text(long_text, chunk_size=220, overlap=40)
        chunks_b = chunk_text(long_text, chunk_size=220, overlap=40)
        self.assertEqual(chunks_a, chunks_b)
        self.assertGreater(len(chunks_a), 2)
        for ch in chunks_a:
            self.assertLessEqual(len(ch), 220)

        docs = [
            {
                "doc_key": "product:TEST-LONG",
                "doc_type": "product",
                "source_table": "ecom_products",
                "content": long_text,
                "metadata": {"sku": "TEST-LONG", "access": {"allowed_roles": ["intern", "analyst", "manager"]}},
            }
        ]
        rows = chunk_documents(docs, chunk_size=220, overlap=40)
        self.assertEqual([r["chunk_index"] for r in rows], list(range(len(rows))))
        self.assertTrue(all(r["content_hash"] == compute_content_hash(r["content"]) for r in rows))

        with self.assertRaises(ValueError):
            chunk_text(short, chunk_size=0)
        with self.assertRaises(ValueError):
            chunk_text(short, chunk_size=100, overlap=100)

    def test_02_ingestion_pep_blocks_non_manager_and_customer_payment_for_intern(self) -> None:
        sample_doc = [
            {
                "doc_key": "product:TEST",
                "doc_type": "product",
                "source_table": "ecom_products",
                "content": "Safe catalog item.",
                "metadata": {},
            }
        ]
        for role in ("intern", "analyst"):
            with self.assertRaises(PermissionError):
                enforce_ingestion_documents(role, sample_doc, operator_id="unit-test")

        # Customer and payment tables must never enter intern-accessible doc_types
        intern_docs = set(policy_pdp.RAG_DOC_TYPES_BY_ROLE["intern"])
        for bad_source in ("ecom_customers", "ecom_customers+ecom_orders", "ecom_payments", "contacts", "leads"):
            for intern_doc_type in ("product", "promotions", "monthly_sales"):
                self.assertIn(intern_doc_type, intern_docs)
                with self.assertRaises(PermissionError):
                    enforce_ingestion_documents(
                        "manager",
                        [
                            {
                                "doc_key": f"bad:{bad_source}:{intern_doc_type}",
                                "doc_type": intern_doc_type,
                                "source_table": bad_source,
                                "content": "Leaked customer or payment content",
                                "metadata": {},
                            }
                        ],
                    )

        # Extracted corpus documents only assign customer & payment sources to non-intern doc_types
        corpus = extract_corpus_documents()
        tagged = enforce_ingestion_documents("manager", corpus, audit=False)
        for doc in tagged:
            src = doc["source_table"].lower()
            allowed_roles = doc["metadata"]["access"]["allowed_roles"]
            if "customer" in src or "payment" in src:
                self.assertNotIn("intern", allowed_roles, f"Intern must not retrieve {doc['doc_key']}")
                self.assertTrue(doc["metadata"]["access"]["restricted_from_intern"])

    def test_03_dry_run_writes_nothing_and_reports_per_doc_type_diff(self) -> None:
        before_conn = sqlite3.connect(self._tmp_db)
        before_chunks = before_conn.execute(
            "SELECT chunk_id, doc_key, doc_type, content_hash, metadata_json FROM rag_chunks ORDER BY chunk_id"
        ).fetchall()
        before_audits = before_conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
        before_conn.close()

        cli = subprocess.run(
            [sys.executable, "-m", "backend.ingestion.pipeline", "--dry-run", "--db", str(self._tmp_db)],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(cli.stderr.strip(), "")
        report = json.loads(cli.stdout)
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["candidate_chunks"], 164)
        self.assertEqual(report["totals"]["add"], 0)
        self.assertEqual(report["totals"]["remove"], 0)
        self.assertEqual(report["totals"]["content_changes"], 0)
        self.assertEqual(report["totals"]["change"] + report["totals"]["keep"], 164)
        self.assertEqual(
            set(report["per_doc_type"].keys()),
            set(policy_pdp.RAG_DOC_TYPES_BY_ROLE["manager"]) - {"uploaded_pdf"},
        )

        # Verify zero writes to rag_chunks or audit_logs during dry-run
        after_conn = sqlite3.connect(self._tmp_db)
        after_chunks = after_conn.execute(
            "SELECT chunk_id, doc_key, doc_type, content_hash, metadata_json FROM rag_chunks ORDER BY chunk_id"
        ).fetchall()
        after_audits = after_conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
        after_conn.close()
        self.assertEqual(before_chunks, after_chunks)
        self.assertEqual(before_audits, after_audits)

        # Mutate temp DB to verify add, change (content + metadata), remove, and keep reporting
        mconn = sqlite3.connect(self._tmp_db)
        mconn.execute("UPDATE rag_chunks SET metadata_json = '{}' WHERE doc_key = 'customer_pii:196'")
        mconn.execute(
            "INSERT INTO ecom_promotions (promotion_id, promo_code, campaign_name, discount_pct, starts_at, ends_at) "
            "VALUES (99, 'WINTER25', 'Winter Clearance', 25, '2026-12-01', '2026-12-31')"
        )
        mconn.execute("UPDATE ecom_products SET base_price = base_price + 10 WHERE sku = 'ELC-EAR-001'")
        mconn.execute(
            "INSERT INTO rag_chunks (doc_key, doc_type, source_table, chunk_index, content, content_hash) "
            "VALUES ('legacy:extra', 'product', 'ecom_products', 0, 'legacy', 'deadbeef')"
        )
        mconn.commit()
        mconn.close()

        mut_report = run_ingestion(role="manager", dry_run=True)
        self.assertEqual(mut_report["per_doc_type"]["promotions"]["add"], 1)
        self.assertGreaterEqual(mut_report["per_doc_type"]["product"]["content_changes"], 1)
        self.assertGreaterEqual(mut_report["per_doc_type"]["product_ops"]["content_changes"], 1)
        self.assertGreaterEqual(mut_report["per_doc_type"]["customer_pii"]["metadata_changes"], 1)
        self.assertEqual(mut_report["per_doc_type"]["product"]["remove"], 1)

    def test_04_ingestion_idempotent_and_preserves_existing_chunks(self) -> None:
        # Strip metadata on one row + add a legacy sentinel chunk to confirm safe metadata update and no deletion
        conn = sqlite3.connect(self._tmp_db)
        conn.execute("UPDATE rag_chunks SET metadata_json = '{}' WHERE doc_key = 'customer_pii:196'")
        conn.execute(
            "INSERT INTO rag_chunks (doc_key, doc_type, source_table, chunk_index, content, content_hash) "
            "VALUES ('legacy:keep_me', 'product', 'ecom_products', 0, 'Legacy note to preserve', 'abc123')"
        )
        conn.commit()
        conn.close()

        # First run attaches missing access metadata cleanly without unnecessary re-embedding
        first = run_ingestion(role="manager", dry_run=False, operator_id="test")
        self.assertFalse(first["dry_run"])
        self.assertEqual(first["embedded_now"], 0)
        self.assertGreaterEqual(first["updated_metadata_only"], 1)
        self.assertEqual(first["updated_metadata_only"] + (first["skipped_unchanged"] - first["updated_metadata_only"]), 164)

        # Re-run dry-run -> 164 kept, only legacy sentinel listed under remove (and NOT deleted!)
        dry2 = run_ingestion(role="manager", dry_run=True)
        self.assertEqual(dry2["totals"]["add"], 0)
        self.assertEqual(dry2["totals"]["change"], 0)
        self.assertEqual(dry2["totals"]["keep"], 164)
        self.assertEqual(dry2["totals"]["remove"], 1)

        # Re-run actual ingestion -> complete no-op (safe to re-run)
        second = run_ingestion(role="manager", dry_run=False, operator_id="test")
        self.assertEqual(second["embedded_now"], 0)
        self.assertEqual(second["added"], 0)
        self.assertEqual(second["updated_content"], 0)
        self.assertEqual(second["updated_metadata_only"], 0)
        self.assertEqual(second["skipped_unchanged"], 164)

        # Sentinel chunk still exists and all 164 chunks carry access metadata
        vconn = sqlite3.connect(self._tmp_db)
        sentinel = vconn.execute("SELECT content FROM rag_chunks WHERE doc_key = 'legacy:keep_me'").fetchone()
        self.assertIsNotNone(sentinel)
        cust_meta = json.loads(
            vconn.execute("SELECT metadata_json FROM rag_chunks WHERE doc_key = 'customer_pii:196'").fetchone()[0]
        )
        vconn.close()
        self.assertEqual(cust_meta["access"]["allowed_roles"], ["manager"])
        self.assertTrue(cust_meta["access"]["restricted_from_intern"])

        # Modifying a product and adding a new promo triggers embedder only for affected chunks
        uconn = sqlite3.connect(self._tmp_db)
        uconn.execute(
            "INSERT INTO ecom_promotions (promotion_id, promo_code, campaign_name, discount_pct, starts_at, ends_at) "
            "VALUES (98, 'FLASH5', 'Flash 5', 5, '2026-12-10', '2026-12-12')"
        )
        uconn.commit()
        uconn.close()

        def fake_embed(texts):
            return np.ones((len(texts), 768), dtype=np.float32) / np.sqrt(768.0)

        with patch("backend.vectorstore.sqlite_store.embed_texts_sync", side_effect=fake_embed):
            third = run_ingestion(role="manager", dry_run=False, operator_id="test")
        self.assertEqual(third["added"], 1)
        self.assertEqual(third["embedded_now"], 1)

    def test_05_api_rag_reindex_auth_and_dry_run(self) -> None:
        anon = self.client.post("/api/rag/reindex", json={"dry_run": True})
        self.assertEqual(anon.status_code, 401)

        for role in ("intern", "analyst"):
            denied = self.client.post("/api/rag/reindex", headers=self._auth_headers(role), json={"dry_run": True})
            self.assertEqual(denied.status_code, 403)

        ok_dry = self.client.post("/api/rag/reindex", headers=self._auth_headers("manager"), json={"dry_run": True})
        self.assertEqual(ok_dry.status_code, 200)
        body = ok_dry.json()
        self.assertTrue(body["dry_run"])
        self.assertEqual(body["total_chunks"], 164)
        self.assertEqual(body["totals"]["change"] + body["totals"]["keep"], 164)

        ok_run = self.client.post("/api/rag/reindex", headers=self._auth_headers("manager"), json={})
        self.assertEqual(ok_run.status_code, 200)
        self.assertFalse(ok_run.json()["dry_run"])
        self.assertEqual(ok_run.json()["total_chunks"], 164)
        self.assertEqual(ok_run.json()["embedded_now"], 0)


if __name__ == "__main__":
    unittest.main()
