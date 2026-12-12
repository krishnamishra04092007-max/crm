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
from backend.security import pdp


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
        token, _ = pdp.create_session_token(role, pdp.DEMO_CREDENTIALS[role]["display_id"])
        return {"Authorization": f"Bearer {token}"}

    def test_01_tests_use_temp_database_never_real_db(self) -> None:
        active = db_client.get_db_path().resolve()
        real_db = db_client.DB_PATH.resolve()
        self.assertNotEqual(active, real_db)
        self.assertEqual(active, self._tmp_db.resolve())

    def test_02_session_secret_required_and_min_32_bytes(self) -> None:
        with patch.dict(os.environ, {"RBAC_SESSION_SECRET": ""}, clear=False):
            with self.assertRaises(RuntimeError) as ctx:
                pdp.get_session_secret()
            self.assertIn("RBAC_SESSION_SECRET", str(ctx.exception))

        with patch.dict(os.environ, {"RBAC_SESSION_SECRET": "short-secret"}, clear=False):
            with self.assertRaises(RuntimeError) as ctx2:
                pdp.get_session_secret()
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
        expected_code, _ = pdp._CAPTCHA_STORE[jti]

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
            code2, _ = pdp._CAPTCHA_STORE[jti2]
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


if __name__ == "__main__":
    unittest.main()
