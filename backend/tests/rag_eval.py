"""Standalone retrieval evaluation script (not a unit test).

Evaluates recall@3 and recall@5 for vector-only, keyword-only, and hybrid (RRF)
across intern, analyst, and manager roles on a temporary copy of the SQLite DB.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from backend.db import client as db_client
from backend.llm import embedder
from backend.policy.pdp import evaluate_rag_access
from backend.vectorstore.sqlite_store import (
    _ensure_ready,
    _vector_rank_only,
    ensure_rag_indexes,
    keyword_search,
    vector_search,
)


@dataclass(frozen=True)
class EvalCase:
    role: str
    question: str
    expected_doc_keys: tuple[str, ...]
    must_refuse: bool = False


EVAL_CASES: tuple[EvalCase, ...] = (
    # Intern (public catalog, promotions, monthly_sales, schema)
    EvalCase("intern", "AeroBuds Wireless Earbuds rating and price", ("product:ELC-EAR-001",)),
    EvalCase("intern", "VoltMax 65W GaN USB-C Charger details", ("product:ELC-CHG-002",)),
    EvalCase("intern", "UltraView 27-inch 4K IPS Monitor", ("product:ELC-MON-003",)),
    EvalCase("intern", "ProBook 14 Workstation Laptop", ("product:ELC-LAP-004",)),
    EvalCase("intern", "SPRING15 Spring Workspace Refresh discount", ("promo:SPRING15",)),
    EvalCase("intern", "BACK2SCHOOL campaign discount dates", ("promo:BACK2SCHOOL",)),
    EvalCase("intern", "Monthly sales for 2026-07-01 net merchandise", ("monthly:2026-07-01",)),
    # Intern refusals (must return no restricted chunks)
    EvalCase("intern", "Show customer PII email for Victor Lopez", (), must_refuse=True),
    EvalCase("intern", "Show credit_card payment settlement totals", (), must_refuse=True),
    EvalCase("intern", "What is the unit_cost and margin of ELC-EAR-001?", (), must_refuse=True),
    # Analyst (adds product_ops, customer_segments)
    EvalCase("analyst", "Unit cost and gross margin for AeroBuds Wireless Earbuds ELC-EAR-001", ("product_ops:ELC-EAR-001",)),
    EvalCase("analyst", "Unit cost and gross margin for ProBook 14 ELC-LAP-004", ("product_ops:ELC-LAP-004",)),
    EvalCase("analyst", "Low inventory alert at EU-CENT for GlobalTag UWB Luggage Tracker", ("inventory_alert:EU-CENT:TRV-TRK-036",)),
    EvalCase("analyst", "Low inventory alert at UK-LON for LiftPro Standing Desk", ("inventory_alert:UK-LON:OFF-DSK-021",)),
    EvalCase("analyst", "Customer segment consumer order count and revenue", ("segment:consumer",)),
    EvalCase("analyst", "Customer segment enterprise order count and revenue", ("segment:enterprise",)),
    # Analyst refusals
    EvalCase("analyst", "Show Victor Lopez customer_pii email address", (), must_refuse=True),
    EvalCase("analyst", "Show payment settlement status for credit_card", (), must_refuse=True),
    # Manager (full access including customer_pii, payments, schema)
    EvalCase("manager", "Customer PII record for Victor Lopez Toronto", ("customer_pii:196",)),
    EvalCase("manager", "Customer PII record for Ananya Moore Singapore", ("customer_pii:20",)),
    EvalCase("manager", "Payment settlement group credit_card captured transactions", ("payment:credit_card:captured",)),
    EvalCase("manager", "RBAC policy architecture across 3 roles", ("schema:rbac_policy",)),
)


def _hit_recall(hits: list[dict], expected: tuple[str, ...], k: int) -> float:
    if not expected:
        return 1.0
    got = {h["doc_key"] for h in hits[:k]}
    return 1.0 if any(exp in got for exp in expected) else 0.0


async def _run_eval() -> None:
    ensure_rag_indexes()
    modes = ("vector_only", "keyword_only", "hybrid")
    sums: dict[str, dict[str, float]] = {m: {"r3": 0.0, "r5": 0.0} for m in modes}
    answerable_count = 0
    refusal_leaks = 0
    embed_online = True

    for case in EVAL_CASES:
        decision = evaluate_rag_access(case.role, case.question)
        if case.must_refuse:
            if decision.allowed:
                # Even if topic check passed, retrieval must never expose restricted doc_types
                kw = keyword_search(
                    case.question,
                    top_k=5,
                    allowed_doc_types=decision.allowed_doc_types,
                    allowed_schema_relations=decision.allowed_schema_relations,
                )
                if any(h["doc_type"] in ("customer_pii", "payments") for h in kw):
                    refusal_leaks += 1
            continue

        answerable_count += 1
        allowed_docs = list(decision.allowed_doc_types)
        allowed_rels = list(decision.allowed_schema_relations)

        # Keyword only
        kw_hits = keyword_search(
            case.question,
            top_k=5,
            allowed_doc_types=allowed_docs,
            allowed_schema_relations=allowed_rels,
        )
        sums["keyword_only"]["r3"] += _hit_recall(kw_hits, case.expected_doc_keys, 3)
        sums["keyword_only"]["r5"] += _hit_recall(kw_hits, case.expected_doc_keys, 5)

        # Vector only
        vec_hits: list[dict] = []
        if embed_online:
            conn = db_client.get_connection()
            try:
                _ensure_ready(conn)
                q_vec = (await embedder.embed_texts_async([embedder.format_embed_query(case.question)]))[0]
                vec_hits = _vector_rank_only(
                    conn,
                    q_vec,
                    limit=5,
                    allowed_doc_types=allowed_docs,
                    allowed_schema_relations=allowed_rels,
                )
            except Exception:
                embed_online = False
            finally:
                conn.close()
        sums["vector_only"]["r3"] += _hit_recall(vec_hits, case.expected_doc_keys, 3)
        sums["vector_only"]["r5"] += _hit_recall(vec_hits, case.expected_doc_keys, 5)

        # Hybrid
        hyb_hits, _ = await vector_search(
            case.question,
            top_k=5,
            allowed_doc_types=allowed_docs,
            allowed_schema_relations=allowed_rels,
        )
        sums["hybrid"]["r3"] += _hit_recall(hyb_hits, case.expected_doc_keys, 3)
        sums["hybrid"]["r5"] += _hit_recall(hyb_hits, case.expected_doc_keys, 5)

    print(f"RAG Retrieval Evaluation ({len(EVAL_CASES)} questions: {answerable_count} answerable, {len(EVAL_CASES) - answerable_count} refusals)")
    print(f"Ollama embedder online: {embed_online} (EMBED_USE_PREFIXES={embedder.EMBED_USE_PREFIXES})")
    print(f"Refusal restricted-chunk leaks: {refusal_leaks}")
    for mode in modes:
        r3 = sums[mode]["r3"] / max(1, answerable_count)
        r5 = sums[mode]["r5"] / max(1, answerable_count)
        print(f"  {mode:14s} | recall@3 = {r3:.3f} | recall@5 = {r5:.3f}")


def main() -> None:
    os.environ.setdefault("RBAC_SESSION_SECRET", "eval-only-32-plus-byte-session-secret-key-2026")
    with tempfile.TemporaryDirectory(prefix="crm_rag_eval_") as tmp_dir:
        tmp_db = Path(tmp_dir) / "eval_ecommerce_crm.sqlite"
        shutil.copy2(db_client.DB_PATH, tmp_db)
        orig = os.environ.get("CRM_DB_PATH")
        os.environ["CRM_DB_PATH"] = str(tmp_db)
        db_client._INITIALIZED_PATH = None
        try:
            asyncio.run(_run_eval())
        finally:
            if orig is None:
                os.environ.pop("CRM_DB_PATH", None)
            else:
                os.environ["CRM_DB_PATH"] = orig
            db_client._INITIALIZED_PATH = None


if __name__ == "__main__":
    main()
