from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np

from backend.db import client as db_client
from backend.query.cache import clear_all_caches
from backend.query.pipeline import enforce_rag_ask, enforce_rag_ask_stream

GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "pipeline_golden.json"
ROLES = ("intern", "analyst", "manager")

QUESTIONS: list[tuple[str, str]] = [
    ("plain_lookup", "best month for electronics"),
    ("analysis", "analyze electronics sales"),
    ("forecast", "predict electronics sales next month"),
    ("ambiguous_category", "sales of appliances"),
    ("unknown_category", "sales of toys"),
    ("restricted_intern_deny", "show customer emails and PII"),
    ("greeting", "hi"),
    ("rag_only", "tell me about BaristaPro Espresso Machine"),
    ("crm_table", "show open CRM deals"),
]


class _FixedDate(date):
    @classmethod
    def today(cls) -> "_FixedDate":
        return cls(2027, 1, 15)


async def _fixed_embed(texts: list[str]) -> np.ndarray:
    vec = np.full((len(texts), 768), 1.0 / np.sqrt(768.0), dtype=np.float32)
    return vec


async def _fixed_llm(**kwargs: Any) -> tuple[str, str]:
    task = kwargs.get("task")
    conversational = kwargs.get("conversational_only")
    role = kwargs.get("role", "")
    if conversational:
        return f"Hello {role}, how can I help today?", "mocked-llm"
    if task == "forecast":
        return (
            "Sales are steady based on historical data.\n"
            "Estimate based on 12 months of data; treat as indicative, not a guarantee.\n"
            "PREDICTION: 10000.00",
            "mocked-llm",
        )
    return f"Grounded summary for {role}.", "mocked-llm"


async def _invented_figure_llm(**kwargs: Any) -> tuple[str, str]:
    return "Revenue surged to $99,999,999.00 in a record spike.", "mocked-llm"


def _mask_volatile(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in ("audit_id", "timestamp", "created_at"):
                out[k] = "<MASKED>" if v is not None else None
            else:
                out[k] = _mask_volatile(v)
        return out
    if isinstance(obj, list):
        return [_mask_volatile(item) for item in obj]
    return obj


async def _collect_stream(role: str, question: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    async for line in enforce_rag_ask_stream(role=role, question=question, operator_id=f"{role}@test"):
        stripped = line.strip()
        if stripped:
            events.append(_mask_volatile(json.loads(stripped)))
    return events


def _run_all_scenarios(tmp_db: Path, tmp_insufficient_db: Path) -> dict[str, Any]:
    results: dict[str, Any] = {}

    with patch("backend.query.pipeline.date", _FixedDate), patch(
        "backend.query.context.date", _FixedDate
    ), patch("backend.vectorstore.sqlite_store.embed_texts_async", side_effect=_fixed_embed), patch(
        "backend.query.pipeline.ask_gemma_llm", side_effect=_fixed_llm
    ):
        os.environ["CRM_DB_PATH"] = str(tmp_db)
        db_client._INITIALIZED_PATH = None

        for role in ROLES:
            role_res: dict[str, Any] = {}
            for label, q in QUESTIONS:
                clear_all_caches()
                ask_out = _mask_volatile(
                    asyncio.run(enforce_rag_ask(role=role, question=q, operator_id=f"{role}@test"))
                )
                clear_all_caches()
                stream_out = asyncio.run(_collect_stream(role, q))
                role_res[label] = {"ask": ask_out, "stream": stream_out}

            # Cache-hit run (same question twice without clearing cache)
            clear_all_caches()
            first_ask = _mask_volatile(
                asyncio.run(enforce_rag_ask(role=role, question="tell me about BaristaPro Espresso Machine", operator_id=f"{role}@test"))
            )
            second_ask = _mask_volatile(
                asyncio.run(enforce_rag_ask(role=role, question="tell me about BaristaPro Espresso Machine", operator_id=f"{role}@test"))
            )
            clear_all_caches()
            first_stream = asyncio.run(_collect_stream(role, "tell me about BaristaPro Espresso Machine"))
            second_stream = asyncio.run(_collect_stream(role, "tell me about BaristaPro Espresso Machine"))
            role_res["cache_hit"] = {
                "ask_1": first_ask,
                "ask_2": second_ask,
                "stream_1": first_stream,
                "stream_2": second_stream,
            }

            results[role] = role_res

        # Forecast with insufficient data (temp DB trimmed to 2 months)
        os.environ["CRM_DB_PATH"] = str(tmp_insufficient_db)
        db_client._INITIALIZED_PATH = None
        results["forecast_insufficient"] = {}
        for role in ROLES:
            clear_all_caches()
            ask_out = _mask_volatile(
                asyncio.run(enforce_rag_ask(role=role, question="predict electronics sales next month", operator_id=f"{role}@test"))
            )
            clear_all_caches()
            stream_out = asyncio.run(_collect_stream(role, "predict electronics sales next month"))
            results["forecast_insufficient"][role] = {"ask": ask_out, "stream": stream_out}

    # Number-check "replaced" case
    os.environ["CRM_DB_PATH"] = str(tmp_db)
    db_client._INITIALIZED_PATH = None
    with patch("backend.query.pipeline.date", _FixedDate), patch(
        "backend.query.context.date", _FixedDate
    ), patch("backend.vectorstore.sqlite_store.embed_texts_async", side_effect=_fixed_embed), patch(
        "backend.query.pipeline.ask_gemma_llm", side_effect=_invented_figure_llm
    ):
        results["number_check_replaced"] = {}
        for role in ROLES:
            clear_all_caches()
            ask_out = _mask_volatile(
                asyncio.run(enforce_rag_ask(role=role, question="analyze electronics sales", operator_id=f"{role}@test"))
            )
            clear_all_caches()
            stream_out = asyncio.run(_collect_stream(role, "analyze electronics sales"))
            results["number_check_replaced"][role] = {"ask": ask_out, "stream": stream_out}

    return results


class PipelineGoldenTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _tmp_insufficient_db: Path
    _orig_crm_db_env: str | None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_golden_test_")
        cls._tmp_db = Path(cls._tmp_dir.name) / "test_ecommerce_crm.sqlite"
        shutil.copy2(db_client.DB_PATH, cls._tmp_db)

        cls._tmp_insufficient_db = Path(cls._tmp_dir.name) / "test_insufficient.sqlite"
        shutil.copy2(db_client.DB_PATH, cls._tmp_insufficient_db)

        cls._orig_crm_db_env = os.environ.get("CRM_DB_PATH")
        os.environ.setdefault("RBAC_SESSION_SECRET", "test-only-32-plus-byte-session-secret-key-2026")
        os.environ["CRM_DB_PATH"] = str(cls._tmp_insufficient_db)
        db_client._INITIALIZED_PATH = None
        conn = db_client.get_connection()
        try:
            conn.execute("DELETE FROM ecom_order_items WHERE order_id IN (SELECT order_id FROM ecom_orders WHERE order_date < '2026-11-01')")
            conn.execute("DELETE FROM ecom_payments WHERE order_id IN (SELECT order_id FROM ecom_orders WHERE order_date < '2026-11-01')")
            conn.execute("DELETE FROM ecom_orders WHERE order_date < '2026-11-01'")
            conn.commit()
        finally:
            conn.close()

        os.environ["CRM_DB_PATH"] = str(cls._tmp_db)
        db_client._INITIALIZED_PATH = None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._orig_crm_db_env is None:
            os.environ.pop("CRM_DB_PATH", None)
        else:
            os.environ["CRM_DB_PATH"] = cls._orig_crm_db_env
        db_client._INITIALIZED_PATH = None
        cls._tmp_dir.cleanup()

    def test_pipeline_matches_golden_snapshot_exactly(self) -> None:
        actual = _run_all_scenarios(self._tmp_db, self._tmp_insufficient_db)
        if os.environ.get("GENERATE_GOLDEN") == "1":
            GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
            GOLDEN_PATH.write_text(json.dumps(actual, indent=2, sort_keys=True), encoding="utf-8")
        self.assertTrue(GOLDEN_PATH.exists(), f"Missing golden file: {GOLDEN_PATH}")
        expected = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
