"""Idempotent user seeding for Philco (python -m backend.philco.seed)."""
from __future__ import annotations

import argparse
import os
import sys

from .db import close_pool, init_pool, system
from .security import hash_password, validate_password_policy

SEED_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("manager@philco.co", "Mara Vance", "manager", "PHILCO_SEED_PASSWORD_MANAGER"),
    ("hr@philco.co", "Hannah Reed", "hr", "PHILCO_SEED_PASSWORD_HR"),
    ("intern@philco.co", "Ian Patel", "intern", "PHILCO_SEED_PASSWORD_INTERN"),
)


def seed_users(*, reset: bool = False) -> dict[str, str]:
    passwords: dict[str, str] = {}
    for email, _, _, env_var in SEED_SPECS:
        pw = os.environ.get(env_var, "")
        if not pw:
            raise ValueError(f"Missing required environment variable {env_var} for {email}.")
        err = validate_password_policy(pw)
        if err:
            raise ValueError(f"Invalid password in {env_var}: {err}")
        passwords[email] = pw

    results: dict[str, str] = {}
    with system() as conn:
        for email, display_name, role, _ in SEED_SPECS:
            existing = conn.execute(
                "SELECT id FROM philco.app_user WHERE lower(email) = lower(%s)",
                (email,),
            ).fetchone()
            pw_hash = hash_password(passwords[email])
            if existing is None:
                conn.execute(
                    "INSERT INTO philco.app_user (email, display_name, role, password_hash) "
                    "VALUES (%s, %s, %s, %s)",
                    (email, display_name, role, pw_hash),
                )
                results[email] = "created"
            elif reset:
                conn.execute(
                    "UPDATE philco.app_user "
                    "SET password_hash = %s, active = true, session_version = session_version + 1 "
                    "WHERE id = %s",
                    (pw_hash, existing[0]),
                )
                results[email] = "reset"
            else:
                results[email] = "unchanged"
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="Reset passwords for existing seed users")
    args = parser.parse_args(argv)
    try:
        init_pool()
        res = seed_users(reset=args.reset)
        for email, status in res.items():
            print(f"{email}: {status}")
        return 0
    except Exception as exc:
        print(f"Seed failed: {exc}", file=sys.stderr)
        return 1
    finally:
        close_pool()


if __name__ == "__main__":
    raise SystemExit(main())
