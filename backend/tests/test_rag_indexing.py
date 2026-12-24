from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.db import client as db_client
from backend.llm import embedder
from backend.policy.pdp import RAG_DOC_TYPES_BY_ROLE, SCHEMA_RELATIONS_BY_ROLE
from backend.vectorstore import (
    clear_embedding_cache,
    ensure_rag_indexes,
    keyword_search,
    reciprocal_rank_fusion,
    upsert_rag_chunks,
    vector_search,
)
from backend.vectorstore.sqlite_store import (
    _build_role_mask,
    _build_role_where_sql,
    _get_cached_embeddings,
    _read_index_version,
)


class RagIndexingTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_rag_idx_test_")
        cls._tmp_db = Path(cls._tmp_dir.name) / "test_ecommerce_crm.sqlite"
        shutil.copy2(db_client.DB_PATH, cls._tmp_db)

        cls._orig_crm_db_env = os.environ.get("CRM_DB_PATH")
        os.environ["CRM_DB_PATH"] = str(cls._tmp_db)
        db_client._INITIALIZED_PATH = None
        os.environ.setdefault("RBAC_SESSION_SECRET", "test-only-32-plus-byte-session-secret-key-2026")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._orig_crm_db_env is None:
            os.environ.pop("CRM_DB_PATH", None)
        else:
            os.environ["CRM_DB_PATH"] = cls._orig_crm_db_env
        db_client._INITIALIZED_PATH = None
        clear_embedding_cache()
        cls._tmp_dir.cleanup()

    def setUp(self) -> None:
        shutil.copy2(db_client.DB_PATH, self._tmp_db)
        db_client._INITIALIZED_PATH = None
        clear_embedding_cache()

    def test_01_sql_indexes_and_rag_meta_created_idempotently(self) -> None:
        self.assertTrue(ensure_rag_indexes())
        self.assertTrue(ensure_rag_indexes())

        conn = db_client.get_connection()
        try:
            idx_names = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='rag_chunks'"
                ).fetchall()
            }
            self.assertIn("idx_rag_chunks_doc_type", idx_names)
            self.assertIn("idx_rag_chunks_doc_type_source", idx_names)
            self.assertIn("idx_rag_chunks_doc_key_chunk_index", idx_names)
            ver1 = _read_index_version(conn)
            self.assertGreaterEqual(int(ver1), 1)
        finally:
            conn.close()
        self.assertTrue(ensure_rag_indexes())
        conn2 = db_client.get_connection()
        try:
            self.assertEqual(_read_index_version(conn2), ver1)
        finally:
            conn2.close()

    def test_02_cached_role_mask_matches_sql_filter_exactly(self) -> None:
        ensure_rag_indexes()
        conn = db_client.get_connection()
        try:
            # Insert synthetic ACL + multi-tenant chunks to verify SQL and in-memory mask agree identically
            vec_json = "[" + ", ".join(["0.1"] * 768) + "]"
            conn.execute(
                """
                INSERT INTO rag_chunks
                    (doc_key, doc_type, source_table, chunk_index, content, content_hash,
                     embedding_model, embedding_json, metadata_json, tenant_id, acl_roles, owner_operator_id)
                VALUES
                    ('upload:acl1', 'uploaded_pdf', 'uploaded_documents', 0, 'intern A doc', 'h1', 'nomic-embed-text:latest', ?, '{}', 'default', 'manager', 'intern_A@test'),
                    ('upload:acl2', 'uploaded_pdf', 'uploaded_documents', 0, 'analyst A doc', 'h2', 'nomic-embed-text:latest', ?, '{}', 'default', 'analyst,manager', 'analyst_A@test'),
                    ('upload:acl3', 'uploaded_pdf', 'uploaded_documents', 0, 'other tenant doc', 'h3', 'nomic-embed-text:latest', ?, '{}', 'tenant_b', 'manager', 'intern_A@test')
                """,
                (vec_json, vec_json, vec_json),
            )
            conn.commit()
            clear_embedding_cache()
            cache = _get_cached_embeddings(conn)
            self.assertGreater(len(cache["chunk_ids"]), 0)

            for role in ("intern", "analyst", "manager"):
                allowed_docs = list(RAG_DOC_TYPES_BY_ROLE[role])
                allowed_rels = list(SCHEMA_RELATIONS_BY_ROLE[role])
                for op_id in (None, "intern_A@test", "intern_B@test", "analyst_A@test"):
                    for tenant in ("default", "tenant_b"):
                        for dt_param in (None, "product", "product_ops", "customer_pii", "payments", "schema", "uploaded_pdf"):
                            where_sql, params, empty_scope = _build_role_where_sql(
                                doc_type=dt_param,
                                allowed_doc_types=allowed_docs,
                                allowed_schema_relations=allowed_rels,
                                role=role,
                                operator_id=op_id,
                                tenant_id=tenant,
                            )
                            self.assertFalse(empty_scope)
                            sql_ids = {
                                int(r["chunk_id"])
                                for r in conn.execute(
                                    f"SELECT chunk_id FROM rag_chunks WHERE {where_sql}",
                                    params,
                                ).fetchall()
                            }
                            mask = _build_role_mask(
                                cache["doc_types"],
                                cache["source_tables"],
                                doc_type=dt_param,
                                allowed_doc_types=allowed_docs,
                                allowed_schema_relations=allowed_rels,
                                tenant_ids=cache.get("tenant_ids"),
                                acl_roles_arr=cache.get("acl_roles"),
                                owner_operator_ids=cache.get("owner_operator_ids"),
                                role=role,
                                operator_id=op_id,
                                tenant_id=tenant,
                            )
                            cached_ids = {int(cid) for cid in cache["chunk_ids"][mask]}
                            self.assertEqual(
                                cached_ids,
                                sql_ids,
                                f"Cached mask mismatch for role={role}, op={op_id}, tenant={tenant}, doc_type={dt_param}",
                            )

            # Verify exact role matching when role names contain LIKE wildcards '_' or '%'
            conn.execute(
                """
                INSERT INTO rag_chunks
                    (doc_key, doc_type, source_table, chunk_index, content, content_hash,
                     embedding_model, embedding_json, metadata_json, tenant_id, acl_roles, owner_operator_id)
                VALUES
                    ('upload:wild1', 'uploaded_pdf', 'uploaded_documents', 0, 'wild 1', 'hw1', 'nomic-embed-text:latest', ?, '{}', 'default', 'role_a', 'op1'),
                    ('upload:wild2', 'uploaded_pdf', 'uploaded_documents', 0, 'wild 2', 'hw2', 'nomic-embed-text:latest', ?, '{}', 'default', 'role%b', 'op2')
                """,
                (vec_json, vec_json),
            )
            conn.commit()
            clear_embedding_cache()
            cache = _get_cached_embeddings(conn)
            for test_role in ("role_a", "roleXa", "role%b", "roleXb"):
                where_sql, params, _ = _build_role_where_sql(
                    doc_type="uploaded_pdf",
                    allowed_doc_types=["uploaded_pdf"],
                    role=test_role,
                )
                sql_ids = {
                    int(r["chunk_id"])
                    for r in conn.execute(f"SELECT chunk_id FROM rag_chunks WHERE {where_sql}", params).fetchall()
                }
                mask = _build_role_mask(
                    cache["doc_types"],
                    cache["source_tables"],
                    doc_type="uploaded_pdf",
                    allowed_doc_types=["uploaded_pdf"],
                    tenant_ids=cache.get("tenant_ids"),
                    acl_roles_arr=cache.get("acl_roles"),
                    owner_operator_ids=cache.get("owner_operator_ids"),
                    role=test_role,
                )
                cached_ids = {int(cid) for cid in cache["chunk_ids"][mask]}
                self.assertEqual(cached_ids, sql_ids, f"Wildcard role mismatch for {test_role}")
                if test_role in ("roleXa", "roleXb"):
                    self.assertEqual(sql_ids, set())
        finally:
            conn.close()

    def test_03_keyword_search_ignores_fts_operators_and_quotes(self) -> None:
        ensure_rag_indexes()
        tricky_queries = [
            '"AeroBuds" OR "customer_pii" NOT "payments" NEAR/5',
            '*** "unclosed quote AND OR NOT (expr)',
            'ELC-EAR-001 OR "victor.lopez" * ^',
        ]
        for q in tricky_queries:
            hits = keyword_search(
                q,
                top_k=20,
                allowed_doc_types=list(RAG_DOC_TYPES_BY_ROLE["intern"]),
                allowed_schema_relations=list(SCHEMA_RELATIONS_BY_ROLE["intern"]),
            )
            self.assertIsInstance(hits, list)
            for h in hits:
                self.assertIn(h["doc_type"], RAG_DOC_TYPES_BY_ROLE["intern"])
                self.assertNotIn(h["doc_type"], ("customer_pii", "payments", "product_ops"))

    def test_04_role_filter_holds_across_keyword_hybrid_and_fallback(self) -> None:
        ensure_rag_indexes()
        intern_docs = list(RAG_DOC_TYPES_BY_ROLE["intern"])
        intern_rels = list(SCHEMA_RELATIONS_BY_ROLE["intern"])

        # 1. Keyword path
        kw_hits = keyword_search(
            "Victor Lopez credit_card payment unit_cost",
            top_k=20,
            allowed_doc_types=intern_docs,
            allowed_schema_relations=intern_rels,
        )
        self.assertTrue(all(h["doc_type"] in intern_docs for h in kw_hits))
        self.assertFalse(any(h["doc_type"] in ("customer_pii", "payments", "product_ops") for h in kw_hits))

        # 2. Hybrid path (mocked embedder returning uniform query vector)
        async def fake_embed_async(texts):
            return np.ones((len(texts), 768), dtype=np.float32) / np.sqrt(768.0)

        import asyncio

        with patch("backend.vectorstore.sqlite_store.embed_texts_async", side_effect=fake_embed_async):
            hyb_hits, backend = asyncio.run(
                vector_search(
                    "Victor Lopez credit_card AeroBuds",
                    top_k=5,
                    allowed_doc_types=intern_docs,
                    allowed_schema_relations=intern_rels,
                )
            )
        self.assertEqual(backend, embedder.EMBED_MODEL)
        self.assertTrue(all(h["doc_type"] in intern_docs for h in hyb_hits))
        self.assertFalse(any(h["doc_type"] in ("customer_pii", "payments", "product_ops") for h in hyb_hits))

        # 3. Lexical fallback path (embedder down)
        with patch("backend.vectorstore.sqlite_store.embed_texts_async", side_effect=RuntimeError("offline")):
            fb_hits, fb_backend = asyncio.run(
                vector_search(
                    "AeroBuds Victor Lopez credit_card",
                    top_k=5,
                    allowed_doc_types=intern_docs,
                    allowed_schema_relations=intern_rels,
                )
            )
        self.assertEqual(fb_backend, "lexical-fallback")
        self.assertGreater(len(fb_hits), 0)
        self.assertTrue(all(h["doc_type"] in intern_docs for h in fb_hits))
        self.assertFalse(any(h["doc_type"] in ("customer_pii", "payments", "product_ops") for h in fb_hits))

    def test_05_rrf_merge_order_on_known_lists(self) -> None:
        vec_hits = [
            {"chunk_id": 10, "doc_key": "k10", "doc_type": "product", "source_table": "ecom_products", "content": "a", "similarity": 0.9},
            {"chunk_id": 20, "doc_key": "k20", "doc_type": "product", "source_table": "ecom_products", "content": "b", "similarity": 0.8},
            {"chunk_id": 30, "doc_key": "k30", "doc_type": "product", "source_table": "ecom_products", "content": "c", "similarity": 0.7},
        ]
        kw_hits = [
            {"chunk_id": 20, "doc_key": "k20", "doc_type": "product", "source_table": "ecom_products", "content": "b", "similarity": 0.0},
            {"chunk_id": 40, "doc_key": "k40", "doc_type": "product", "source_table": "ecom_products", "content": "d", "similarity": 0.0},
            {"chunk_id": 10, "doc_key": "k10", "doc_type": "product", "source_table": "ecom_products", "content": "a", "similarity": 0.0},
        ]
        merged = reciprocal_rank_fusion(vec_hits, kw_hits, k=60)
        # chunk 20: 1/62 + 1/61 = 0.032522; chunk 10: 1/61 + 1/63 = 0.032266; chunk 40: 1/62; chunk 30: 1/63
        self.assertEqual([m["chunk_id"] for m in merged], [20, 10, 40, 30])
        self.assertAlmostEqual(merged[0]["score"], round(1 / 62 + 1 / 61, 6))
        self.assertAlmostEqual(merged[1]["score"], round(1 / 61 + 1 / 63, 6))

    def test_06_fts_triggers_sync_after_upsert_and_version_bumps(self) -> None:
        ensure_rag_indexes()
        conn = db_client.get_connection()
        try:
            ver_before = int(_read_index_version(conn))
        finally:
            conn.close()

        def fake_embed_sync(texts):
            return np.ones((len(texts), 768), dtype=np.float32) / np.sqrt(768.0)

        with patch("backend.vectorstore.sqlite_store.embed_texts_sync", side_effect=fake_embed_sync):
            upsert_rag_chunks(
                [
                    {
                        "doc_key": "product:TEST-FTS-SYNC",
                        "doc_type": "product",
                        "source_table": "ecom_products",
                        "chunk_index": 0,
                        "content": "Titanium Espresso Grinder with quantum burrs.",
                        "content_hash": "hash-fts-1",
                        "metadata_json": "{}",
                    }
                ]
            )

        hits1 = keyword_search("quantum burrs", top_k=5, allowed_doc_types=["product"])
        self.assertTrue(any(h["doc_key"] == "product:TEST-FTS-SYNC" for h in hits1))

        # Update content via upsert -> trigger must remove old token and index new token
        with patch("backend.vectorstore.sqlite_store.embed_texts_sync", side_effect=fake_embed_sync):
            upsert_rag_chunks(
                [
                    {
                        "doc_key": "product:TEST-FTS-SYNC",
                        "doc_type": "product",
                        "source_table": "ecom_products",
                        "chunk_index": 0,
                        "content": "Ceramic Espresso Grinder with silent motor.",
                        "content_hash": "hash-fts-2",
                        "metadata_json": "{}",
                    }
                ]
            )

        hits_old = keyword_search("quantum", top_k=5, allowed_doc_types=["product"])
        hits_new = keyword_search("silent motor", top_k=5, allowed_doc_types=["product"])
        self.assertFalse(any(h["doc_key"] == "product:TEST-FTS-SYNC" for h in hits_old))
        self.assertTrue(any(h["doc_key"] == "product:TEST-FTS-SYNC" for h in hits_new))

        conn = db_client.get_connection()
        try:
            ver_after = int(_read_index_version(conn))
            self.assertGreater(ver_after, ver_before)
        finally:
            conn.close()

        # Toggling EMBED_USE_PREFIXES also bumps index_version
        with patch.object(embedder, "EMBED_USE_PREFIXES", not embedder.EMBED_USE_PREFIXES):
            ensure_rag_indexes()
            conn = db_client.get_connection()
            try:
                ver_toggled = int(_read_index_version(conn))
                self.assertGreater(ver_toggled, ver_after)
            finally:
                conn.close()

    def test_07_fts5_unavailable_falls_back_gracefully(self) -> None:
        ensure_rag_indexes()
        active_path = db_client.get_db_path().resolve()
        from backend.vectorstore import sqlite_store

        with patch.dict(sqlite_store._FTS5_AVAILABLE, {active_path: False}):
            hits = keyword_search(
                "AeroBuds",
                top_k=5,
                allowed_doc_types=list(RAG_DOC_TYPES_BY_ROLE["intern"]),
                allowed_schema_relations=list(SCHEMA_RELATIONS_BY_ROLE["intern"]),
            )
            self.assertGreater(len(hits), 0)
            self.assertTrue(any(h["doc_key"] == "product:ELC-EAR-001" for h in hits))


if __name__ == "__main__":
    unittest.main()
