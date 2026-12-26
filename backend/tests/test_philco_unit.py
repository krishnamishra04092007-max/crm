"""Unit tests for Philco API CORS, intent routing, LLM prompt, async concurrency, grounding, and RLS task-list filtering."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
import time
import types
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient


def _ensure_psycopg_stubs() -> None:
    if importlib.util.find_spec("psycopg_pool") is not None:
        return
    pg_mod = types.ModuleType("psycopg")
    pg_rows = types.ModuleType("psycopg.rows")
    pg_rows.dict_row = object()
    pg_errors = types.ModuleType("psycopg.errors")
    for err_name in ("InsufficientPrivilege", "RaiseException", "UniqueViolation", "ForeignKeyViolation"):
        setattr(pg_errors, err_name, type(err_name, (Exception,), {}))
    pg_sql = types.ModuleType("psycopg.sql")
    pg_sql.SQL = MagicMock()
    pg_sql.Identifier = MagicMock()
    pg_sql.Literal = MagicMock()
    pg_mod.rows = pg_rows
    pg_mod.errors = pg_errors
    pg_mod.sql = pg_sql
    pool_mod = types.ModuleType("psycopg_pool")
    pool_mod.ConnectionPool = MagicMock()
    sys.modules.setdefault("psycopg", pg_mod)
    sys.modules.setdefault("psycopg.rows", pg_rows)
    sys.modules.setdefault("psycopg.errors", pg_errors)
    sys.modules.setdefault("psycopg.sql", pg_sql)
    sys.modules.setdefault("psycopg_pool", pool_mod)


_ensure_psycopg_stubs()

from backend.philco.capabilities import has_capability
from backend.philco.copilot import (
    _check_response_grounding,
    _handle_task_list,
    classify_intent,
    run_philco_copilot,
)
from backend.philco.llm import PHILCO_SYSTEM_PROMPT, build_philco_system_prompt
from backend.philco.routes import require_user
from backend.philco_main import app


class PhilcoUnitTests(unittest.TestCase):
    def test_01_cors_exposes_x_total_count_header(self) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        origin = "http://localhost:5174"

        opt = client.options(
            "/api/philco/tasks",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(opt.status_code, 200)
        self.assertEqual(opt.headers.get("access-control-allow-origin"), origin)

        with patch("backend.philco.routes.system", side_effect=RuntimeError("no db")):
            get_res = client.get("/api/philco/health", headers={"Origin": origin})
        expose_get = get_res.headers.get("access-control-expose-headers", "")
        self.assertIn("X-Total-Count", expose_get)

    def test_02_intent_routing_table_25_plus_phrasings(self) -> None:
        # (query, expected_intent, allowed_roles)
        cases: list[tuple[str, str, set[str]]] = [
            # Required 3 edge cases
            ("What is the billing process in the handbook?", "handbook_faq", {"manager", "hr", "intern"}),
            ("What does 'pending' mean for an invoice?", "passage_search", {"manager", "hr", "intern"}),
            ("Does this matter for my onboarding?", "handbook_faq", {"manager", "hr", "intern"}),
            ("Why does this matter right now?", "passage_search", {"manager", "hr", "intern"}),
            # Matter-listing phrases -> matters_wip (manager only)
            ("Show open matters", "matters_wip", {"manager"}),
            ("List matters in progress", "matters_wip", {"manager"}),
            ("Show matters WIP and budget cap", "matters_wip", {"manager"}),
            ("Active matters summary", "matters_wip", {"manager"}),
            # Billing overdue data queries (manager only)
            ("Show overdue invoices", "billing_overdue", {"manager"}),
            ("How much is overdue on invoices?", "billing_overdue", {"manager"}),
            ("List unpaid invoices", "billing_overdue", {"manager"}),
            ("Show pending invoices", "billing_overdue", {"manager"}),
            # Billing summary / forecast / rates (manager only)
            ("Show billing summary", "billing_summary", {"manager"}),
            ("What is our total revenue?", "billing_summary", {"manager"}),
            ("Forecast next month billing", "billing_forecast", {"manager"}),
            ("What are the hourly rates?", "billing_rates", {"manager"}),
            # Handbook / FAQ / policies (all roles)
            ("What is the leave policy?", "handbook_faq", {"manager", "hr", "intern"}),
            ("Show onboarding checklist", "handbook_faq", {"manager", "hr", "intern"}),
            ("Show billing FAQ", "handbook_faq", {"manager", "hr", "intern"}),
            ("What are the bar council compliance rules?", "handbook_faq", {"manager", "hr", "intern"}),
            # Tasks & greetings
            ("Hello!", "greeting", {"manager", "hr", "intern"}),
            ("Show task T-000001", "task_detail", {"manager", "hr", "intern"}),
            ("Show my team tasks", "task_list", {"manager", "hr", "intern"}),
            ("Show Task Team 2 tasks", "task_list", {"manager", "hr", "intern"}),
            # Clients & practice areas
            ("List client directory", "client_directory", {"manager", "hr"}),
            ("Show client retainer and YTD billed", "client_financials", {"manager"}),
            ("List practice areas and headcount", "practice_areas", {"manager"}),
        ]
        self.assertGreaterEqual(len(cases), 25)

        for query, expected_intent, allowed_roles in cases:
            with self.subTest(query=query):
                got = classify_intent(query)
                self.assertEqual(got, expected_intent)
                for role in ("manager", "hr", "intern"):
                    self.assertEqual(has_capability(role, got), role in allowed_roles)

    def test_03_philco_system_prompt_has_no_ecommerce_persona(self) -> None:
        prompt = build_philco_system_prompt("intern", "Sample excerpt")
        self.assertIn(PHILCO_SYSTEM_PROMPT, prompt)
        self.assertNotIn("e-commerce", prompt.lower())
        self.assertNotIn("Commerce & CRM", prompt)

    def test_04_concurrent_copilot_queries_overlap_without_blocking_event_loop(self) -> None:
        fake_user = {
            "id": "u-1",
            "email": "manager@philco.co",
            "display_name": "Mara Vance",
            "role": "manager",
            "session_version": 1,
        }
        app.dependency_overrides[require_user] = lambda: fake_user

        def slow_sync_handler(role: str, as_of: str):
            time.sleep(0.2)
            return (
                {
                    "title": "Slow Test",
                    "badge": "Manager",
                    "restricted": False,
                    "body": "Completed slow handler.",
                    "bullets": [],
                    "resources": [],
                    "meta": f"as of {as_of}",
                },
                set(),
                1,
            )

        async def run_two() -> float:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                t0 = time.perf_counter()
                r1, r2 = await asyncio.gather(
                    ac.post("/api/philco/copilot/query", json={"query": "Show billing summary"}),
                    ac.post("/api/philco/copilot/query", json={"query": "Show billing summary"}),
                )
                elapsed = time.perf_counter() - t0
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r2.status_code, 200)
                return elapsed

        try:
            with (
                patch("backend.philco.copilot._get_as_of", return_value=("2025-12-31", None)),
                patch("backend.philco.copilot._handle_billing_summary", side_effect=slow_sync_handler),
                patch("backend.philco.copilot.record_audit", return_value=None),
            ):
                elapsed = asyncio.run(run_two())
            # Two 0.2s sync calls running concurrently in to_thread should overlap (< 0.35s)
            self.assertLess(elapsed, 0.35)
        finally:
            app.dependency_overrides.pop(require_user, None)

    def test_05_grounding_catches_fabricated_id_in_bullet_and_resource(self) -> None:
        self.assertTrue(
            _check_response_grounding(
                {
                    "body": "Here is your summary.",
                    "bullets": ["Review fabricated task T-999999 immediately."],
                    "resources": [],
                },
                retrieved_ids={"T-000001"},
            )
        )
        self.assertTrue(
            _check_response_grounding(
                {
                    "body": "Here is your summary.",
                    "bullets": [],
                    "resources": ["INV-12345"],
                },
                retrieved_ids=set(),
            )
        )

        # End-to-end in run_philco_copilot: fabricated ID in bullet triggers fallback
        def handler_with_bad_bullet(role: str, as_of: str):
            return (
                {
                    "title": "Matters",
                    "badge": "Manager",
                    "restricted": False,
                    "body": "Valid body.",
                    "bullets": ["Fabricated matter M-99999"],
                    "resources": [],
                    "meta": f"as of {as_of}",
                },
                {"M-00001"},
                1,
            )

        fake_user = {"id": "u-1", "email": "manager@philco.co", "role": "manager"}
        with (
            patch("backend.philco.copilot._get_as_of", return_value=("2025-12-31", None)),
            patch("backend.philco.copilot._handle_matters_wip", side_effect=handler_with_bad_bullet),
            patch("backend.philco.copilot.record_audit", return_value=None),
        ):
            res = asyncio.run(run_philco_copilot("Show open matters", fake_user))
        self.assertIn("could not be verified", res["body"])
        self.assertEqual(res["bullets"], [])

    def test_06_task_list_hidden_team_returns_no_visible_tasks_message(self) -> None:
        mock_cur = MagicMock()
        # Both counts and rows are empty because RLS hides Task Team 2 / HR Operations from intern
        mock_cur.execute.return_value.fetchall.return_value = []
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        @contextmanager
        def fake_scoped(_role: str):
            yield mock_conn

        with patch("backend.philco.copilot.scoped", side_effect=fake_scoped):
            for role, q in (
                ("intern", "Show Task Team 2 tasks"),
                ("intern", "Show HR Operations tasks"),
                ("hr", "Show Task Team 2 tasks"),
            ):
                with self.subTest(role=role, query=q):
                    resp, ids, cnt = _handle_task_list(q, role, "2025-12-31")
                    self.assertEqual(resp["body"], "No visible tasks match that filter.")
                    self.assertEqual(resp["bullets"], [])
                    self.assertEqual(cnt, 0)
                    self.assertEqual(ids, set())
