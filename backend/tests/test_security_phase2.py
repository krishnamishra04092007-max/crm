from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.crm.repositories import mask_activity, mask_contact, mask_text_pii
from backend.db import client as db_client
from backend.main import app
from backend.policy import pdp as policy_pdp
from backend.policy.pep import session as pep_session


def _b64u_decode_json(segment: str) -> dict:
    pad = "=" * ((4 - len(segment) % 4) % 4)
    raw = base64.urlsafe_b64decode((segment + pad).encode("ascii"))
    return json.loads(raw.decode("utf-8"))


class Phase2SecurityTests(unittest.TestCase):
    _tmp_dir: tempfile.TemporaryDirectory[str]
    _tmp_db: Path
    _orig_crm_db_env: str | None
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="crm_sec_test_")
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

    def test_01_tests_use_temp_database_never_real_db(self) -> None:
        active = db_client.get_db_path().resolve()
        real_db = db_client.DB_PATH.resolve()
        self.assertNotEqual(active, real_db)
        self.assertEqual(active, self._tmp_db.resolve())

    def test_02_session_secret_required_and_min_32_bytes(self) -> None:
        with patch.dict(os.environ, {"RBAC_SESSION_SECRET": ""}, clear=False):
            with self.assertRaises(RuntimeError) as ctx:
                policy_pdp.get_session_secret()
            self.assertIn("RBAC_SESSION_SECRET", str(ctx.exception))

        with patch.dict(os.environ, {"RBAC_SESSION_SECRET": "short-secret"}, clear=False):
            with self.assertRaises(RuntimeError) as ctx2:
                policy_pdp.get_session_secret()
            self.assertIn("32 bytes", str(ctx2.exception))

        # Startup check fails when RBAC_SESSION_SECRET is missing/empty even if .env exists
        with tempfile.TemporaryDirectory() as empty_dir:
            env = dict(os.environ)
            env["RBAC_SESSION_SECRET"] = ""
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
            proc = subprocess.run(
                [sys.executable, "-c", "import backend.main"],
                cwd=empty_dir,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("RBAC_SESSION_SECRET", proc.stderr)

    def test_03_all_23_previously_unauthenticated_routes_require_session(self) -> None:
        routes_23: list[tuple[str, str, dict | None]] = [
            ("GET", "/api/rbac/matrix", None),
            ("GET", "/api/pipelines", None),
            ("POST", "/api/pipelines", {"name": "Unauthorized Pipe"}),
            ("PATCH", "/api/pipelines", {"pipeline_id": 1, "rotting_days": 10}),
            ("PATCH", "/api/leads/1", {"status": "Qualified"}),
            ("DELETE", "/api/leads/1", None),
            ("POST", "/api/leads/1/convert", {}),
            ("PATCH", "/api/contacts/1", {"city": "NYC"}),
            ("DELETE", "/api/contacts/1", None),
            ("GET", "/api/accounts", None),
            ("POST", "/api/accounts", {"name": "Unauthorized Corp"}),
            ("DELETE", "/api/accounts/1", None),
            ("GET", "/api/activities", None),
            ("POST", "/api/activities", {"title": "Unauthorized Task"}),
            ("PATCH", "/api/activities/1", {"is_done": 1}),
            ("DELETE", "/api/activities/1", None),
            ("GET", "/api/quotes", None),
            ("POST", "/api/quotes", {"subject": "Unauthorized Quote"}),
            ("PATCH", "/api/quotes/1", {"status": "Sent"}),
            ("DELETE", "/api/quotes/1", None),
            ("GET", "/api/attributes", None),
            ("POST", "/api/attributes", {"label": "Region"}),
            ("DELETE", "/api/attributes?id=1", None),
        ]
        self.assertEqual(len(routes_23), 23)

        for method, path, payload in routes_23:
            with self.subTest(method=method, path=path):
                res = self.client.request(method, path, json=payload)
                self.assertEqual(res.status_code, 401, f"{method} {path} returned {res.status_code}")

    def test_04_read_fallback_and_write_routes_return_401_when_anonymous(self) -> None:
        anon_401_routes: list[tuple[str, str, dict | None]] = [
            ("GET", "/api/dashboard", None),
            ("GET", "/api/search?q=Barista", None),
            ("GET", "/api/deals", None),
            ("GET", "/api/deals/1", None),
            ("GET", "/api/leads", None),
            ("GET", "/api/contacts", None),
            ("GET", "/api/products", None),
            ("POST", "/api/deals", {"title": "No Auth Deal"}),
            ("PATCH", "/api/deals/1", {"title": "No Auth Update"}),
            ("DELETE", "/api/deals/1", None),
            ("POST", "/api/leads", {"title": "No Auth", "first_name": "Test"}),
            ("POST", "/api/contacts", {"first_name": "Test"}),
            ("POST", "/api/products", {"sku": "NOAUTH-1", "name": "NoAuth"}),
            ("POST", "/api/rag/reindex", {}),
        ]
        for method, path, payload in anon_401_routes:
            with self.subTest(method=method, path=path):
                res = self.client.request(method, path, json=payload)
                self.assertEqual(res.status_code, 401, f"{method} {path} returned {res.status_code}")

    def test_05_quick_switch_gated_by_allow_demo_switch_and_cookie_httponly(self) -> None:
        with patch.dict(os.environ, {"ALLOW_DEMO_SWITCH": "false"}, clear=False):
            sess_res = self.client.get("/api/auth/session")
            self.assertEqual(sess_res.status_code, 401)
            self.assertFalse(sess_res.json().get("allow_demo_switch"))

            res = self.client.post("/api/auth/verify", json={"role": "manager", "quick_switch": True})
            self.assertEqual(res.status_code, 403)
            self.assertFalse(res.json().get("verified"))

        with patch.dict(os.environ, {"ALLOW_DEMO_SWITCH": "true"}, clear=False):
            res = self.client.post("/api/auth/verify", json={"role": "analyst", "quick_switch": True})
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json().get("verified"))
            set_cookie = res.headers.get("set-cookie", "")
            self.assertIn("crm_rbac_session=", set_cookie)
            self.assertIn("httponly", set_cookie.lower())

    def test_06_captcha_server_side_single_use_and_env_pins(self) -> None:
        cap_res = self.client.get("/api/auth/captcha")
        self.assertEqual(cap_res.status_code, 200)
        cap_data = cap_res.json()
        self.assertNotIn("spoken_hint", cap_data)
        token = cap_data["captcha_token"]
        payload = _b64u_decode_json(token.split(".")[0])
        self.assertNotIn("code", payload)
        jti = payload["jti"]

        # Read expected answer directly from server-side store for test verification
        expected_code, _ = pep_session._CAPTCHA_STORE[jti]

        with patch.dict(os.environ, {"ALLOW_DEMO_SWITCH": "false"}, clear=False):
            # Wrong PIN fails
            bad_res = self.client.post(
                "/api/auth/verify",
                json={
                    "role": "manager",
                    "operator_id": "manager_lead@company.local",
                    "pin": "WRONG-PIN",
                    "captcha_input": expected_code,
                    "captcha_token": token,
                    "quick_switch": False,
                },
            )
            self.assertEqual(bad_res.status_code, 401)

            # Replaying the consumed CAPTCHA fails even with the right PIN
            replay_res = self.client.post(
                "/api/auth/verify",
                json={
                    "role": "manager",
                    "operator_id": "manager_lead@company.local",
                    "pin": "TEST-MGR-2026",
                    "captcha_input": expected_code,
                    "captcha_token": token,
                    "quick_switch": False,
                },
            )
            self.assertEqual(replay_res.status_code, 401)

            # Fresh CAPTCHA + env PIN succeeds and sets HttpOnly cookie
            cap2 = self.client.get("/api/auth/captcha").json()
            jti2 = _b64u_decode_json(cap2["captcha_token"].split(".")[0])["jti"]
            code2, _ = pep_session._CAPTCHA_STORE[jti2]
            ok_res = self.client.post(
                "/api/auth/verify",
                json={
                    "role": "manager",
                    "operator_id": "manager_lead@company.local",
                    "pin": "TEST-MGR-2026",
                    "captcha_input": code2,
                    "captcha_token": cap2["captcha_token"],
                    "quick_switch": False,
                },
            )
            self.assertEqual(ok_res.status_code, 200)
            self.assertTrue(ok_res.json().get("verified"))
            self.assertIn("httponly", ok_res.headers.get("set-cookie", "").lower())

    def test_07_rbac_matrix_requires_auth_and_has_no_pins(self) -> None:
        self.assertEqual(self.client.get("/api/rbac/matrix").status_code, 401)
        res = self.client.get("/api/rbac/matrix", headers=self._auth_headers("intern"))
        self.assertEqual(res.status_code, 200)
        body = res.json()
        for role_name, prof in body["roles"].items():
            self.assertNotIn("demo_pin", prof, f"demo_pin leaked for {role_name}")
            self.assertNotIn("pin", prof, f"pin leaked for {role_name}")

    def test_08_quotes_intern_403_and_deal_detail_empty_quotes_for_intern(self) -> None:
        intern_h = self._auth_headers("intern")
        analyst_h = self._auth_headers("analyst")

        q_intern = self.client.get("/api/quotes", headers=intern_h)
        self.assertEqual(q_intern.status_code, 403)

        q_analyst = self.client.get("/api/quotes", headers=analyst_h)
        self.assertEqual(q_analyst.status_code, 200)

        d_intern = self.client.get("/api/deals/1", headers=intern_h)
        self.assertEqual(d_intern.status_code, 200)
        self.assertEqual(d_intern.json()["quotes"], [])

    def test_09_pdp_denies_unauthorized_mutations_across_roles(self) -> None:
        intern_h = self._auth_headers("intern")
        analyst_h = self._auth_headers("analyst")

        # Intern denied write access
        self.assertEqual(self.client.post("/api/leads", headers=intern_h, json={"title": "L", "first_name": "A"}).status_code, 403)
        self.assertEqual(self.client.patch("/api/leads/1", headers=intern_h, json={"status": "Qualified"}).status_code, 403)
        self.assertEqual(self.client.post("/api/leads/1/convert", headers=intern_h, json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/activities", headers=intern_h, json={"title": "Call"}).status_code, 403)
        self.assertEqual(self.client.post("/api/quotes", headers=intern_h, json={"subject": "Q"}).status_code, 403)

        # Analyst denied manager-only actions
        self.assertEqual(self.client.delete("/api/leads/1", headers=analyst_h).status_code, 403)
        self.assertEqual(self.client.post("/api/contacts", headers=analyst_h, json={"first_name": "C"}).status_code, 403)
        self.assertEqual(self.client.patch("/api/contacts/1", headers=analyst_h, json={"city": "LA"}).status_code, 403)
        self.assertEqual(self.client.delete("/api/contacts/1", headers=analyst_h).status_code, 403)
        self.assertEqual(self.client.post("/api/pipelines", headers=analyst_h, json={"name": "P"}).status_code, 403)
        self.assertEqual(self.client.post("/api/attributes", headers=analyst_h, json={"label": "A"}).status_code, 403)
        self.assertEqual(self.client.post("/api/rag/reindex", headers=analyst_h, json={}).status_code, 403)

    def test_10_lead_contact_and_activity_masking_by_role(self) -> None:
        analyst_h = self._auth_headers("analyst")
        intern_h = self._auth_headers("intern")
        manager_h = self._auth_headers("manager")

        # Lead create & patch return masked email/phone for analyst
        create_lead = self.client.post(
            "/api/leads",
            headers=analyst_h,
            json={
                "title": "Masking Test Lead",
                "first_name": "Elena",
                "last_name": "Vance",
                "email": "elena.vance@acme.example",
                "phone": "415-555-0192",
                "company": "Acme Masking Co",
                "notes": "Call elena.vance@acme.example or 415-555-0192",
            },
        )
        self.assertEqual(create_lead.status_code, 201)
        lead = create_lead.json()["lead"]
        self.assertEqual(lead["email"], "***@acme.example")
        self.assertEqual(lead["phone"], "•••-•••-0192")
        self.assertNotIn("elena.vance@acme.example", lead["notes"])
        self.assertNotIn("415-555-0192", lead["notes"])

        patch_lead = self.client.patch(
            f"/api/leads/{lead['id']}",
            headers=analyst_h,
            json={"email": "new.elena@acme.example", "phone": "+1 415 555 8899"},
        )
        self.assertEqual(patch_lead.status_code, 200)
        self.assertEqual(patch_lead.json()["lead"]["email"], "***@acme.example")
        self.assertEqual(patch_lead.json()["lead"]["phone"], "•••-•••-8899")

        # Lead convert masks deal contact_email for analyst
        conv = self.client.post(f"/api/leads/{lead['id']}/convert", headers=analyst_h, json={})
        self.assertEqual(conv.status_code, 201)
        self.assertEqual(conv.json()["deal"]["contact_email"], "***@acme.example")

        # Contact masking helper & manager write route
        masked_c = mask_contact({"email": "ceo@corp.example", "phone": "212-555-7744"}, "intern")
        self.assertEqual(masked_c["email"], "restricted@masked")
        self.assertEqual(masked_c["phone"], "•••-•••-7744")

        c_mgr = self.client.post(
            "/api/contacts",
            headers=manager_h,
            json={"first_name": "Bob", "email": "bob@corp.example", "phone": "212-555-1234"},
        )
        self.assertEqual(c_mgr.status_code, 201)
        self.assertEqual(c_mgr.json()["contact"]["email"], "bob@corp.example")

        # Activity notes & descriptions mask emails and phone numbers by role
        act_res = self.client.post(
            "/api/activities",
            headers=analyst_h,
            json={
                "type": "Note",
                "title": "Follow up with jane.doe@vendor.org",
                "description": "Reach jane.doe@vendor.org at (415) 555-4321 before 2026-12-31.",
            },
        )
        self.assertEqual(act_res.status_code, 201)
        act_body = act_res.json()["activity"]
        self.assertIn("***@vendor.org", act_body["title"])
        self.assertIn("***@vendor.org", act_body["description"])
        self.assertIn("•••-•••-4321", act_body["description"])
        self.assertIn("2026-12-31", act_body["description"])  # dates preserved

        # Intern sees restricted@masked; manager sees raw PII
        act_intern = self.client.get("/api/activities", headers=intern_h).json()["activities"]
        match_intern = next(a for a in act_intern if a["id"] == act_body["id"])
        self.assertIn("restricted@masked", match_intern["description"])
        self.assertIn("•••-•••-4321", match_intern["description"])

        act_mgr = self.client.get("/api/activities", headers=manager_h).json()["activities"]
        match_mgr = next(a for a in act_mgr if a["id"] == act_body["id"])
        self.assertIn("jane.doe@vendor.org", match_mgr["description"])
        self.assertIn("(415) 555-4321", match_mgr["description"])

        # Direct unit check for mask_text_pii & mask_activity
        self.assertEqual(
            mask_text_pii("Email a@b.com or call +1-800-555-0199", "intern"),
            "Email restricted@masked or call •••-•••-0199",
        )
        self.assertEqual(
            mask_activity({"title": "a@b.com", "description": "415-555-0199"}, "manager")["description"],
            "415-555-0199",
        )

    def test_11_cors_restricted_to_frontend_origin(self) -> None:
        evil = self.client.options(
            "/api/health",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        self.assertNotEqual(evil.headers.get("access-control-allow-origin"), "*")
        self.assertNotEqual(evil.headers.get("access-control-allow-origin"), "https://evil.example")

        good = self.client.options(
            "/api/health",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(good.headers.get("access-control-allow-origin"), "http://localhost:3000")
        self.assertEqual(good.headers.get("access-control-allow-credentials"), "true")

    def test_12_all_write_routes_succeed_for_allowed_roles(self) -> None:
        intern_h = self._auth_headers("intern")
        analyst_h = self._auth_headers("analyst")
        manager_h = self._auth_headers("manager")

        # 1-2. Auth verify (tested in test_05/06) + DELETE /api/auth/verify
        signout = self.client.delete("/api/auth/verify")
        self.assertEqual(signout.status_code, 200)
        self.assertTrue(signout.json().get("signedOut"))

        # 3-6. Copilot / RAG POST routes (simulate offline Ollama so tests never wait on network timeouts)
        with (
            patch("backend.vectorstore.sqlite_store.embed_texts_async", side_effect=ConnectionError("offline")),
            patch("backend.query.pipeline.ask_gemma_llm", return_value=(None, "fallback")),
        ):
            ask_res = self.client.post("/api/copilot/ask", headers=intern_h, json={"question": "Show monthly revenue trend"})
            self.assertEqual(ask_res.status_code, 200)
            self.assertTrue(ask_res.json().get("allowed"))

            rag_res = self.client.post("/api/rag/search", headers=intern_h, json={"query": "BaristaPro espresso"})
            self.assertEqual(rag_res.status_code, 200)
            self.assertTrue(rag_res.json().get("allowed"))

        reindex_res = self.client.post("/api/rag/reindex", headers=manager_h, json={"force": False})
        self.assertEqual(reindex_res.status_code, 200)
        self.assertIn("total_chunks", reindex_res.json())

        sql_res = self.client.post("/api/copilot/sql", headers=intern_h, json={"query_id": "monthly_revenue_trend", "limit": 3})
        self.assertEqual(sql_res.status_code, 200)
        self.assertTrue(sql_res.json().get("allowed"))

        # 7-9. Deals POST / PATCH (analyst) / DELETE (manager)
        d_create = self.client.post("/api/deals", headers=analyst_h, json={"title": "Phase2 Test Deal", "value": 5000})
        self.assertEqual(d_create.status_code, 201)
        deal_id = d_create.json()["deal"]["id"]

        d_patch = self.client.patch(f"/api/deals/{deal_id}", headers=analyst_h, json={"value": 7500})
        self.assertEqual(d_patch.status_code, 200)
        self.assertEqual(d_patch.json()["deal"]["value"], 7500)

        d_del = self.client.delete(f"/api/deals/{deal_id}", headers=manager_h)
        self.assertEqual(d_del.status_code, 200)
        self.assertTrue(d_del.json()["deleted"])

        # 10-11. Pipelines POST / PATCH (manager)
        p_create = self.client.post("/api/pipelines", headers=manager_h, json={"name": "Phase2 Pipeline", "rotting_days": 21})
        self.assertEqual(p_create.status_code, 201)
        pipe_id = p_create.json()["id"]

        p_patch = self.client.patch("/api/pipelines", headers=manager_h, json={"pipeline_id": pipe_id, "rotting_days": 30})
        self.assertEqual(p_patch.status_code, 200)
        self.assertTrue(any(p["id"] == pipe_id and p["rotting_days"] == 30 for p in p_patch.json()["pipelines"]))

        # 12-15. Leads POST / PATCH / convert (analyst) / DELETE (manager)
        l_create = self.client.post(
            "/api/leads",
            headers=analyst_h,
            json={"title": "Phase2 Lead", "first_name": "Sam", "email": "sam@phase2.test", "company": "Phase2 Inc"},
        )
        self.assertEqual(l_create.status_code, 201)
        lead_id = l_create.json()["lead"]["id"]

        l_patch = self.client.patch(f"/api/leads/{lead_id}", headers=analyst_h, json={"status": "Qualified"})
        self.assertEqual(l_patch.status_code, 200)
        self.assertEqual(l_patch.json()["lead"]["status"], "Qualified")

        l_conv = self.client.post(f"/api/leads/{lead_id}/convert", headers=analyst_h, json={})
        self.assertEqual(l_conv.status_code, 201)
        self.assertIn("deal", l_conv.json())

        l_del = self.client.delete(f"/api/leads/{lead_id}", headers=manager_h)
        self.assertEqual(l_del.status_code, 200)
        self.assertTrue(l_del.json()["deleted"])

        # 16-18. Contacts POST / PATCH / DELETE (manager)
        c_create = self.client.post(
            "/api/contacts",
            headers=manager_h,
            json={"first_name": "Pat", "last_name": "Lee", "email": "pat@phase2.test"},
        )
        self.assertEqual(c_create.status_code, 201)
        contact_id = c_create.json()["contact"]["id"]

        c_patch = self.client.patch(f"/api/contacts/{contact_id}", headers=manager_h, json={"city": "Austin"})
        self.assertEqual(c_patch.status_code, 200)
        self.assertEqual(c_patch.json()["contact"]["city"], "Austin")

        c_del = self.client.delete(f"/api/contacts/{contact_id}", headers=manager_h)
        self.assertEqual(c_del.status_code, 200)
        self.assertTrue(c_del.json()["deleted"])

        # 19-20. Accounts POST (analyst) / DELETE (manager)
        acc_create = self.client.post("/api/accounts", headers=analyst_h, json={"name": "Phase2 Account"})
        self.assertEqual(acc_create.status_code, 201)
        acc_id = acc_create.json()["account"]["id"]

        acc_del = self.client.delete(f"/api/accounts/{acc_id}", headers=manager_h)
        self.assertEqual(acc_del.status_code, 200)
        self.assertTrue(acc_del.json()["deleted"])

        # 21-23. Activities POST / PATCH (analyst) / DELETE (manager)
        act_create = self.client.post("/api/activities", headers=analyst_h, json={"title": "Phase2 Task", "type": "Task"})
        self.assertEqual(act_create.status_code, 201)
        act_id = act_create.json()["activity"]["id"]

        act_patch = self.client.patch(f"/api/activities/{act_id}", headers=analyst_h, json={"is_done": 1})
        self.assertEqual(act_patch.status_code, 200)
        self.assertEqual(act_patch.json()["activity"]["is_done"], 1)

        act_del = self.client.delete(f"/api/activities/{act_id}", headers=manager_h)
        self.assertEqual(act_del.status_code, 200)
        self.assertTrue(act_del.json()["deleted"])

        # 24. Products POST (manager)
        prod_create = self.client.post(
            "/api/products",
            headers=manager_h,
            json={"sku": "P2-TEST-999", "name": "Phase2 Widget", "unit_price": 49.0},
        )
        self.assertEqual(prod_create.status_code, 201)
        self.assertEqual(prod_create.json()["product"]["sku"], "P2-TEST-999")

        # 25-27. Quotes POST (analyst & manager) / PATCH (analyst) / DELETE (manager)
        q_analyst = self.client.post(
            "/api/quotes",
            headers=analyst_h,
            json={
                "subject": "Phase2 Analyst Quote",
                "items": [{"name": "Widget", "quantity": 2, "unit_price": 50.0, "discount_pct": 10}],
            },
        )
        self.assertEqual(q_analyst.status_code, 201)
        quote_id = q_analyst.json()["quote"]["id"]
        self.assertAlmostEqual(q_analyst.json()["quote"]["grand_total"], 90.0)

        q_mgr = self.client.post(
            "/api/quotes",
            headers=manager_h,
            json={"subject": "Phase2 Manager Quote"},
        )
        self.assertEqual(q_mgr.status_code, 201)
        quote_mgr_id = q_mgr.json()["quote"]["id"]

        q_patch = self.client.patch(f"/api/quotes/{quote_id}", headers=analyst_h, json={"status": "Sent"})
        self.assertEqual(q_patch.status_code, 200)
        self.assertEqual(q_patch.json()["quote"]["status"], "Sent")

        self.assertTrue(self.client.delete(f"/api/quotes/{quote_id}", headers=manager_h).json()["deleted"])
        self.assertTrue(self.client.delete(f"/api/quotes/{quote_mgr_id}", headers=manager_h).json()["deleted"])

        # 28-29. Attributes POST / DELETE (manager)
        attr_create = self.client.post(
            "/api/attributes",
            headers=manager_h,
            json={"entity_type": "deal", "label": "Phase2 Tier", "field_type": "text"},
        )
        self.assertEqual(attr_create.status_code, 201)
        created_attr = next(a for a in attr_create.json()["attributes"] if a["label"] == "Phase2 Tier")

        attr_del = self.client.delete(f"/api/attributes?id={created_attr['id']}", headers=manager_h)
        self.assertEqual(attr_del.status_code, 200)
        self.assertFalse(any(a["id"] == created_attr["id"] for a in attr_del.json()["attributes"]))

    def test_13_pdp_is_single_source_of_truth_for_sql_columns(self) -> None:
        analyst_h = self._auth_headers("analyst")

        # Baseline: analyst sees base_margin in public_catalog
        res_before = self.client.post(
            "/api/copilot/sql",
            headers=analyst_h,
            json={"query_id": "public_catalog", "limit": 2},
        )
        self.assertEqual(res_before.status_code, 200)
        body_before = res_before.json()
        self.assertIn("base_margin", body_before["columns"])
        self.assertTrue(all("base_margin" in row for row in body_before["rows"]))

        # Remove base_margin & unit_cost from PDP rule -> SQL results immediately drop them
        orig_cols = list(policy_pdp.SQL_ACCESS_RULES["public_catalog"]["columns_by_role"]["analyst"])
        trimmed_cols = [c for c in orig_cols if c not in ("base_margin", "unit_cost")]
        with patch.dict(
            policy_pdp.SQL_ACCESS_RULES["public_catalog"]["columns_by_role"],
            {"analyst": trimmed_cols},
        ):
            res_after = self.client.post(
                "/api/copilot/sql",
                headers=analyst_h,
                json={"query_id": "public_catalog", "limit": 2},
            )
            self.assertEqual(res_after.status_code, 200)
            body_after = res_after.json()
            self.assertNotIn("base_margin", body_after["columns"])
            self.assertNotIn("unit_cost", body_after["columns"])
            self.assertNotIn("base_margin", body_after["sql"])
            self.assertNotIn("unit_cost", body_after["sql"])
            self.assertTrue(all("base_margin" not in row and "unit_cost" not in row for row in body_after["rows"]))

    def test_14_orders_line_items_order_date_date_only_for_analyst(self) -> None:
        analyst_h = self._auth_headers("analyst")
        manager_h = self._auth_headers("manager")

        res_analyst = self.client.post(
            "/api/copilot/sql",
            headers=analyst_h,
            json={"query_id": "orders_line_items", "limit": 3},
        )
        self.assertEqual(res_analyst.status_code, 200)
        analyst_rows = res_analyst.json()["rows"]
        self.assertGreater(len(analyst_rows), 0)
        for row in analyst_rows:
            self.assertEqual(len(row["order_date"]), 10)
            self.assertRegex(row["order_date"], r"^\d{4}-\d{2}-\d{2}$")

        res_manager = self.client.post(
            "/api/copilot/sql",
            headers=manager_h,
            json={"query_id": "orders_line_items", "limit": 3},
        )
        self.assertEqual(res_manager.status_code, 200)
        manager_rows = res_manager.json()["rows"]
        self.assertGreater(len(manager_rows), 0)
        for row in manager_rows:
            self.assertGreater(len(row["order_date"]), 10)

    def test_15_registered_routes_match_baseline_46(self) -> None:
        expected_routes = sorted([
            ("/api/accounts", ("GET",)),
            ("/api/accounts", ("POST",)),
            ("/api/accounts/{account_id}", ("DELETE",)),
            ("/api/activities", ("GET",)),
            ("/api/activities", ("POST",)),
            ("/api/activities/{activity_id}", ("DELETE",)),
            ("/api/activities/{activity_id}", ("PATCH",)),
            ("/api/attributes", ("DELETE",)),
            ("/api/attributes", ("GET",)),
            ("/api/attributes", ("POST",)),
            ("/api/auth/captcha", ("GET",)),
            ("/api/auth/session", ("GET",)),
            ("/api/auth/verify", ("DELETE",)),
            ("/api/auth/verify", ("POST",)),
            ("/api/contacts", ("GET",)),
            ("/api/contacts", ("POST",)),
            ("/api/contacts/{contact_id}", ("DELETE",)),
            ("/api/contacts/{contact_id}", ("PATCH",)),
            ("/api/copilot/ask", ("POST",)),
            ("/api/copilot/ask-stream", ("POST",)),
            ("/api/copilot/sql", ("POST",)),
            ("/api/dashboard", ("GET",)),
            ("/api/deals", ("GET",)),
            ("/api/deals", ("POST",)),
            ("/api/deals/{deal_id}", ("DELETE",)),
            ("/api/deals/{deal_id}", ("GET",)),
            ("/api/deals/{deal_id}", ("PATCH",)),
            ("/api/health", ("GET",)),
            ("/api/leads", ("GET",)),
            ("/api/leads", ("POST",)),
            ("/api/leads/{lead_id}", ("DELETE",)),
            ("/api/leads/{lead_id}", ("PATCH",)),
            ("/api/leads/{lead_id}/convert", ("POST",)),
            ("/api/pipelines", ("GET",)),
            ("/api/pipelines", ("PATCH",)),
            ("/api/pipelines", ("POST",)),
            ("/api/products", ("GET",)),
            ("/api/products", ("POST",)),
            ("/api/quotes", ("GET",)),
            ("/api/quotes", ("POST",)),
            ("/api/quotes/{quote_id}", ("DELETE",)),
            ("/api/quotes/{quote_id}", ("PATCH",)),
            ("/api/rag/reindex", ("POST",)),
            ("/api/rag/search", ("POST",)),
            ("/api/rbac/audit-logs", ("GET",)),
            ("/api/rbac/matrix", ("GET",)),
            ("/api/search", ("GET",)),
        ])
        def _iter_routes(routes_list):
            for r in routes_list:
                if hasattr(r, "original_router"):
                    yield from _iter_routes(r.original_router.routes)
                else:
                    yield r

        actual_routes = sorted(
            (
                r.path,
                tuple(sorted(m for m in (r.methods or set()) if m not in ("HEAD", "OPTIONS"))),
            )
            for r in _iter_routes(app.routes)
            if hasattr(r, "methods") and r.path.startswith("/api/")
        )
        self.assertEqual(len(actual_routes), 47)
        self.assertEqual(actual_routes, expected_routes)


if __name__ == "__main__":
    unittest.main()
