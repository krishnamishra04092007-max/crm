from __future__ import annotations

import os
import secrets
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

TEST_DSN = os.environ.get("PHILCO_TEST_DATABASE_URL", "").strip()

if TEST_DSN:
    import psycopg
    from fastapi.testclient import TestClient

    from backend.philco.db import close_pool, init_pool, scoped, system, verify_app_connection
    from backend.philco.security import (
        COOKIE_NAME,
        LOGIN_THROTTLE,
        create_session_cookie,
    )
    from backend.philco.seed import seed_users
    from backend.philco_main import app


@unittest.skipUnless(TEST_DSN, "PHILCO_TEST_DATABASE_URL is not set; skipping Philco PostgreSQL API tests.")
class PhilcoApiTests(unittest.TestCase):
    _orig_env: dict[str, str | None]
    _passwords: dict[str, str]
    _app_dsn: str
    client: TestClient

    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_env = {
            k: os.environ.get(k)
            for k in (
                "PHILCO_APP_DATABASE_URL",
                "PHILCO_DATABASE_URL",
                "PHILCO_APP_PASSWORD",
                "PHILCO_SESSION_SECRET",
                "PHILCO_SEED_PASSWORD_MANAGER",
                "PHILCO_SEED_PASSWORD_HR",
                "PHILCO_SEED_PASSWORD_INTERN",
            )
        }
        app_pw = "AppTestPw-" + secrets.token_urlsafe(12)
        cls._passwords = {
            "manager": "MgrTestPw-" + secrets.token_urlsafe(12),
            "hr": "HrTestPw-" + secrets.token_urlsafe(12),
            "intern": "IntTestPw-" + secrets.token_urlsafe(12),
        }
        os.environ["PHILCO_DATABASE_URL"] = TEST_DSN
        os.environ["PHILCO_APP_PASSWORD"] = app_pw
        os.environ["PHILCO_SESSION_SECRET"] = "philco-test-session-secret-" + secrets.token_urlsafe(24)
        os.environ["PHILCO_SEED_PASSWORD_MANAGER"] = cls._passwords["manager"]
        os.environ["PHILCO_SEED_PASSWORD_HR"] = cls._passwords["hr"]
        os.environ["PHILCO_SEED_PASSWORD_INTERN"] = cls._passwords["intern"]

        # Run setup.py install --mb 1 on the throwaway DB if philco schema isn't present yet
        philco_pg_dir = str(Path(__file__).resolve().parents[2] / "database" / "philco-postgres")
        if philco_pg_dir not in sys.path:
            sys.path.insert(0, philco_pg_dir)
        import setup as philco_setup

        with psycopg.connect(TEST_DSN, connect_timeout=8) as boot_conn:
            has_schema = boot_conn.execute("SELECT to_regnamespace('philco') IS NOT NULL").fetchone()[0]
            if not has_schema:
                philco_setup.install(boot_conn, 1_000_000)
            else:
                philco_setup.ensure_app_role(boot_conn)

            info = boot_conn.info
            cls._app_dsn = (
                f"host={info.host} port={info.port} dbname={info.dbname} "
                f"user=philco_app password={app_pw}"
            )

        os.environ["PHILCO_APP_DATABASE_URL"] = cls._app_dsn
        close_pool()
        init_pool()
        seed_users(reset=True)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        close_pool()
        for k, v in cls._orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def setUp(self) -> None:
        self.client.cookies.clear()
        LOGIN_THROTTLE.reset()

    def _login(self, role: str) -> dict:
        email = f"{role}@philco.co"
        res = self.client.post(
            "/api/philco/auth/login",
            json={"email": email, "password": self._passwords[role]},
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["user"]

    def test_01_auth_security_cookie_tamper_expiry_throttle_and_deactivation(self) -> None:
        # Wrong password & unknown email return identical error text
        r_wrong = self.client.post(
            "/api/philco/auth/login",
            json={"email": "intern@philco.co", "password": "wrong-password-123"},
        )
        r_unknown = self.client.post(
            "/api/philco/auth/login",
            json={"email": "nobody@philco.co", "password": "wrong-password-123"},
        )
        self.assertEqual(r_wrong.status_code, 401)
        self.assertEqual(r_unknown.status_code, 401)
        self.assertEqual(r_wrong.json()["error"], "Invalid email or password")
        self.assertEqual(r_unknown.json()["error"], "Invalid email or password")

        # Throttle after 5 failures
        LOGIN_THROTTLE.reset()
        for _ in range(5):
            r = self.client.post(
                "/api/philco/auth/login",
                json={"email": "throttle@philco.co", "password": "wrong-password-123"},
            )
            self.assertEqual(r.status_code, 401)
        r_blocked = self.client.post(
            "/api/philco/auth/login",
            json={"email": "throttle@philco.co", "password": "wrong-password-123"},
        )
        self.assertEqual(r_blocked.status_code, 429)
        LOGIN_THROTTLE.reset()

        # Login ok + logout invalidates
        user = self._login("intern")
        self.assertEqual(user["role"], "intern")
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 200)

        # Tampered cookie rejected
        orig_cookie = self.client.cookies.get(COOKIE_NAME)
        assert orig_cookie is not None
        self.client.cookies.clear()
        self.client.cookies.set(COOKIE_NAME, orig_cookie[:-4] + "0000")
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 401)

        # Expired cookie rejected
        with system() as conn:
            uid, sv = conn.execute(
                "SELECT id::text, session_version FROM philco.app_user WHERE email = 'intern@philco.co'"
            ).fetchone()
        expired_tok = create_session_cookie(uid, sv, now=1.0)
        self.client.cookies.clear()
        self.client.cookies.set(COOKIE_NAME, expired_tok)
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 401)

        # Injecting role='manager' into a signed cookie payload for intern does nothing (DB role wins)
        import base64, hashlib, hmac, json, time
        from backend.philco.config import get_session_secret
        forged_payload = base64.urlsafe_b64encode(
            json.dumps({"user_id": uid, "session_version": sv, "role": "manager", "exp": int(time.time()) + 3600}).encode()
        ).rstrip(b"=").decode("ascii")
        forged_sig = hmac.new(get_session_secret(), forged_payload.encode("ascii"), hashlib.sha256).hexdigest()
        self.client.cookies.clear()
        self.client.cookies.set(COOKIE_NAME, f"{forged_payload}.{forged_sig}")
        r_me_forged = self.client.get("/api/philco/auth/me")
        self.assertEqual(r_me_forged.status_code, 200)
        self.assertEqual(r_me_forged.json()["user"]["role"], "intern")

        # Logout clears cookie
        self.client.cookies.clear()
        self._login("intern")
        self.assertEqual(self.client.post("/api/philco/auth/logout").status_code, 204)
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 401)

        # Password change bumps session_version -> old cookie rejected, new cookie works
        self._login("intern")
        old_cookie = self.client.cookies.get(COOKIE_NAME)
        new_pw = "NewInternPw-" + secrets.token_urlsafe(12)
        r_pw = self.client.post(
            "/api/philco/auth/password",
            json={"currentPassword": self._passwords["intern"], "newPassword": new_pw},
        )
        self.assertEqual(r_pw.status_code, 200)
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 200)
        self.client.cookies.clear()
        self.client.cookies.set(COOKIE_NAME, old_cookie or "")
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 401)
        # Restore intern password for subsequent tests
        with system() as conn:
            from backend.philco.security import hash_password
            conn.execute(
                "UPDATE philco.app_user SET password_hash = %s WHERE email = 'intern@philco.co'",
                (hash_password(self._passwords["intern"]),),
            )

        # Deactivated user rejected even with valid cookie
        self._login("intern")
        with system() as conn:
            conn.execute("UPDATE philco.app_user SET active = false WHERE email = 'intern@philco.co'")
        self.assertEqual(self.client.get("/api/philco/auth/me").status_code, 401)
        with system() as conn:
            conn.execute("UPDATE philco.app_user SET active = true WHERE email = 'intern@philco.co'")

    def test_02_role_endpoint_matrix_and_column_filtering(self) -> None:
        # Health works unauthenticated and exposes no version/DSN details
        r_health = self.client.get("/api/philco/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json(), {"status": "ok", "database": "reachable"})

        # Unauthenticated gets 401 on protected routes
        self.assertEqual(self.client.get("/api/philco/tasks").status_code, 401)
        self.assertEqual(self.client.get("/api/philco/workspace").status_code, 401)
        self.assertEqual(self.client.get("/api/philco/users").status_code, 401)
        self.assertEqual(self.client.get("/api/philco/audit").status_code, 401)
        self.assertEqual(self.client.get("/api/philco/billing/summary").status_code, 401)

        matrix = {
            "manager": {
                "users_get": 200,
                "billing": 200,
                "audit_get": 200,
                "copilot": 501,
            },
            "hr": {
                "users_get": 200,
                "billing": 403,
                "audit_get": 403,
                "copilot": 501,
            },
            "intern": {
                "users_get": 403,
                "billing": 403,
                "audit_get": 403,
                "copilot": 501,
            },
        }
        for role, expected in matrix.items():
            self.client.cookies.clear()
            self._login(role)
            self.assertEqual(self.client.get("/api/philco/users").status_code, expected["users_get"])
            self.assertEqual(self.client.get("/api/philco/billing/summary").status_code, expected["billing"])
            self.assertEqual(self.client.get("/api/philco/audit").status_code, expected["audit_get"])
            self.assertEqual(
                self.client.post("/api/philco/copilot/query", json={"query": "hello"}).status_code,
                expected["copilot"],
            )

            # Tasks column filtering
            r_tasks = self.client.get("/api/philco/tasks?limit=10")
            self.assertEqual(r_tasks.status_code, 200)
            self.assertIn("X-Total-Count", r_tasks.headers)
            tasks = r_tasks.json()
            self.assertGreater(len(tasks), 0)
            if role == "manager":
                self.assertIn("hourlyRateUsd", tasks[0])
            else:
                for t in tasks:
                    self.assertNotIn("hourlyRateUsd", t)
                    self.assertNotIn("hourly_rate_usd", t)

            # Workspace scoping
            r_ws = self.client.get("/api/philco/workspace")
            self.assertEqual(r_ws.status_code, 200)
            ws = r_ws.json()
            if role == "intern":
                self.assertEqual(ws["clients"], [])
                self.assertEqual(ws["matters"], [])
                self.assertEqual(ws["practice_areas"], [])
                self.assertEqual(ws["billing_rates"], [])
            elif role == "hr":
                self.assertGreater(len(ws["clients"]), 0)
                self.assertNotIn("retainerUsd", ws["clients"][0])
                self.assertNotIn("billedYtdUsd", ws["clients"][0])
                self.assertEqual(ws["matters"], [])
                self.assertEqual(ws["practice_areas"], [])
                self.assertEqual(ws["billing_rates"], [])
            else:
                self.assertGreater(len(ws["clients"]), 0)
                self.assertIn("retainerUsd", ws["clients"][0])
                self.assertGreater(len(ws["matters"]), 0)
                self.assertGreater(len(ws["practice_areas"]), 0)
                self.assertGreater(len(ws["billing_rates"]), 0)

    def test_03_user_management_rules(self) -> None:
        # HR can create intern, cannot create hr/manager, cannot delete non-intern
        self._login("hr")
        temp_intern_pw = "TempIntPw-" + secrets.token_urlsafe(12)
        r_bad_role = self.client.post(
            "/api/philco/users",
            json={"email": "newmgr@philco.co", "roleLabel": "Manager", "password": temp_intern_pw},
        )
        self.assertEqual(r_bad_role.status_code, 403)

        r_ok = self.client.post(
            "/api/philco/users",
            json={"email": "Temp.Intern@philco.co", "roleLabel": "Intern", "password": temp_intern_pw},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertNotIn("password", r_ok.json()["account"])
        self.assertNotIn("password_hash", r_ok.json()["account"])

        # Case-insensitive duplicate rejected
        r_dup = self.client.post(
            "/api/philco/users",
            json={"email": "temp.intern@philco.co", "roleLabel": "Intern", "password": temp_intern_pw},
        )
        self.assertEqual(r_dup.status_code, 409)

        # HR cannot delete manager
        self.assertEqual(self.client.delete("/api/philco/users/manager@philco.co").status_code, 403)
        # HR can delete intern
        self.assertEqual(self.client.delete("/api/philco/users/temp.intern@philco.co").status_code, 204)

        # Manager cannot delete themselves or the last active manager
        self._login("manager")
        self.assertEqual(self.client.delete("/api/philco/users/manager@philco.co").status_code, 400)

    def test_04_task_status_transitions_and_db_trigger(self) -> None:
        # Intern cannot update non-visible task T-000017 (404 without leaking existence)
        self._login("intern")
        r_invis = self.client.patch("/api/philco/tasks/T-000017/status", json={"status": "in_progress"})
        self.assertEqual(r_invis.status_code, 404)

        # Intern cannot approve visible task T-000001 (trigger rejects)
        r_bad_trans = self.client.patch("/api/philco/tasks/T-000001/status", json={"status": "approved"})
        self.assertEqual(r_bad_trans.status_code, 403)

        # Direct DB trigger check via scoped('intern')
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with scoped("intern") as conn:
                conn.execute("UPDATE philco.tasks SET title = 'hacked' WHERE id = 'T-000001'")

        # Manager can set any valid status (restore original status afterwards)
        self._login("manager")
        with scoped("manager") as conn:
            orig_status = conn.execute("SELECT status FROM philco.tasks WHERE id = 'T-000001'").fetchone()[0]
        r_mgr = self.client.patch("/api/philco/tasks/T-000001/status", json={"status": "approved"})
        self.assertEqual(r_mgr.status_code, 200)
        self.assertEqual(r_mgr.json(), {"id": "T-000001", "status": "approved"})
        self.client.patch("/api/philco/tasks/T-000001/status", json={"status": orig_status})

    def test_05_audit_append_only_and_no_actor_spoof(self) -> None:
        self._login("intern")
        r_post = self.client.post(
            "/api/philco/audit",
            json={
                "action": "view_task",
                "target": "T-000001",
                "actor_email": "manager@philco.co",
                "actor_role": "manager",
                "detail": {"note": "test"},
            },
        )
        self.assertEqual(r_post.status_code, 200)
        self.assertEqual(r_post.json()["actorEmail"], "intern@philco.co")
        self.assertEqual(r_post.json()["actorRole"], "intern")

        # > 4 KB rejected
        r_big = self.client.post("/api/philco/audit", json={"action": "big", "detail": {"blob": "x" * 5000}})
        self.assertEqual(r_big.status_code, 413)

        # DELETE rejected even for manager
        self._login("manager")
        r_del = self.client.delete("/api/philco/audit")
        self.assertEqual(r_del.status_code, 403)
        self.assertEqual(r_del.json()["error"], "Audit log is append-only")

    def test_06_startup_guard_and_seed_password_policy(self) -> None:
        # Superuser connection must be refused by verify_app_connection
        with psycopg.connect(TEST_DSN, connect_timeout=8) as super_conn:
            with self.assertRaises(RuntimeError):
                verify_app_connection(super_conn)

        # Seed rejects short password & 12345678
        with patch.dict(os.environ, {"PHILCO_SEED_PASSWORD_INTERN": "12345678"}):
            with self.assertRaises(ValueError):
                seed_users(reset=False)
        with patch.dict(os.environ, {"PHILCO_SEED_PASSWORD_INTERN": "short11char"}):
            with self.assertRaises(ValueError):
                seed_users(reset=False)

        # Seed is idempotent without --reset
        res_idem = seed_users(reset=False)
        self.assertEqual(
            res_idem,
            {
                "manager@philco.co": "unchanged",
                "hr@philco.co": "unchanged",
                "intern@philco.co": "unchanged",
            },
        )
