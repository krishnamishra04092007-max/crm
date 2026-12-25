"""Install, migrate and verify an isolated, synthetic Philco PostgreSQL dataset."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from time import monotonic

import psycopg
from psycopg import errors as pg_errors
from psycopg import sql

from corpus import AS_OF, VERSION, passages

SQL = Path(__file__).resolve().parent / "sql"
GROUPS = ("philco_manager", "philco_hr", "philco_intern")
NON_MANAGER_TASK_COLUMNS = (
    "id, team, matter_id, title, practice, status, "
    "owner, assignee, reviewer, office, created_at, due, "
    "hours_logged, summary, steps, resources, visible_to"
)
COUNTED_TABLES = ("tasks", "messages", "handbook", "passage")


def connect():
    dsn = os.environ.get("PHILCO_DATABASE_URL")
    if not dsn:
        raise SystemExit("Set PHILCO_DATABASE_URL using the developer's PostgreSQL connection settings.")
    try:
        return psycopg.connect(dsn, connect_timeout=8)
    except psycopg.OperationalError:
        raise SystemExit("PostgreSQL connection failed. Check the host, database and credentials.") from None


def ensure_app_role(conn):
    app_pw = os.environ.get("PHILCO_APP_PASSWORD", "")
    if not app_pw:
        raise ValueError("Set PHILCO_APP_PASSWORD in your environment before running install or migrate.")
    exists = conn.execute("SELECT EXISTS(SELECT FROM pg_roles WHERE rolname='philco_app')").fetchone()[0]
    verb = "ALTER ROLE" if exists else "CREATE ROLE"
    stmt = (
        f"{verb} philco_app WITH LOGIN NOSUPERUSER NOBYPASSRLS "
        "NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT PASSWORD {}"
    )
    conn.execute(sql.SQL(stmt).format(sql.Literal(app_pw)))


def capture_role_counts(conn):
    counts = {}
    for group in GROUPS:
        role_counts = {}
        with conn.transaction():
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(group)))
            for table in COUNTED_TABLES:
                role_counts[table] = conn.execute(
                    sql.SQL("SELECT count(id) FROM philco.{}").format(sql.Identifier(table))
                ).fetchone()[0]
            conn.execute("RESET ROLE")
        counts[group] = role_counts
    return counts


def load_passages(conn, target):
    digest = hashlib.sha256()
    count = total = 0
    milestone = 50_000_000
    with conn.cursor() as cur, cur.copy(
        "COPY philco.passage (id,task_id,section,kind,title,body) FROM STDIN"
    ) as copy:
        for row in passages(target):
            copy.write_row(row)
            content = row[-1].encode("utf-8")
            digest.update(content)
            digest.update(b"\n")
            total += len(content)
            count += 1
            if total >= milestone:
                print(f"Sent {total / 1_000_000:.0f} MB of source text to PostgreSQL", flush=True)
                milestone += 50_000_000
    conn.execute(
        "INSERT INTO philco.dataset_release "
        "(id,generator_version,as_of,target_bytes,body_bytes,passage_count,content_sha256) "
        "VALUES (1,%s,%s,%s,%s,%s,%s)",
        (VERSION, AS_OF, target, total, count, digest.hexdigest()),
    )


def _expect_privilege_error(conn, query, params=None, label="query"):
    try:
        with conn.transaction():
            conn.execute(query, params)
    except pg_errors.InsufficientPrivilege:
        return True
    raise ValueError(f"Expected permission denied for {label}, but it succeeded")


def _verify_app_login_restrictions(conn, checks):
    row = conn.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname='philco_app'"
    ).fetchone()
    if not row or row[0] or row[1]:
        raise ValueError("philco_app must exist with NOSUPERUSER and NOBYPASSRLS")
    checks["philco_app_not_superuser_not_bypassrls"] = "passed"

    session_user = conn.execute("SELECT session_user").fetchone()[0]
    with conn.transaction():
        if conn.execute("SELECT current_user").fetchone()[0] != "philco_app":
            conn.execute("SET LOCAL ROLE philco_app")

        for table in COUNTED_TABLES:
            cnt = conn.execute(
                sql.SQL("SELECT count(id) FROM philco.{}").format(sql.Identifier(table))
            ).fetchone()[0]
            if cnt != 0:
                raise ValueError(f"philco_app without SET ROLE saw {cnt} rows in philco.{table}")
        checks["philco_app_zero_rows_without_set_role"] = "passed"

        _expect_privilege_error(conn, "SELECT count(*) FROM philco.invoices", label="philco_app on invoices")
        _expect_privilege_error(conn, "SELECT count(*) FROM philco.clients", label="philco_app on clients")
        checks["philco_app_denied_invoices_and_clients"] = "passed"

        if session_user == "philco_app":
            _expect_privilege_error(conn, "SET LOCAL ROLE philco_bootstrap", label="philco_app SET ROLE philco_bootstrap")
        else:
            app_pw = os.environ.get("PHILCO_APP_PASSWORD", "")
            tested_live_conn = False
            if app_pw:
                info = conn.info
                try:
                    with psycopg.connect(
                        host=info.host,
                        port=info.port,
                        dbname=info.dbname,
                        user="philco_app",
                        password=app_pw,
                        connect_timeout=8,
                    ) as app_conn:
                        _expect_privilege_error(
                            app_conn,
                            "SET LOCAL ROLE philco_bootstrap",
                            label="philco_app SET ROLE philco_bootstrap",
                        )
                        tested_live_conn = True
                except pg_errors.OperationalError:
                    # During install() before commit, philco_app is not yet visible to a second connection.
                    tested_live_conn = False
            if not tested_live_conn:
                can_set = conn.execute(
                    "SELECT pg_has_role('philco_app', 'philco_bootstrap', 'SET')"
                ).fetchone()[0]
                if can_set:
                    raise ValueError("philco_app must not be able to SET ROLE philco_bootstrap")
        checks["philco_app_cannot_set_role_bootstrap"] = "passed"

        # audit_log: INSERT allowed; UPDATE/DELETE denied by privilege
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO philco.audit_log (actor_role, action, target, outcome) "
                    "VALUES ('system', 'verify_probe', 'philco.audit_log', 'allow')"
                )
                _expect_privilege_error(
                    conn,
                    "UPDATE philco.audit_log SET action = 'tampered'",
                    label="philco_app UPDATE audit_log",
                )
                _expect_privilege_error(
                    conn,
                    "DELETE FROM philco.audit_log",
                    label="philco_app DELETE audit_log",
                )
                raise _RollbackProbe()
        except _RollbackProbe:
            pass
        checks["audit_log_insert_only_for_app"] = "passed"

        # app_user case-insensitive email uniqueness
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO philco.app_user (email, display_name, role, password_hash) "
                    "VALUES ('Verify.Case@Example.Invalid', 'Verify Probe', 'intern', 'probe-placeholder')"
                )
                try:
                    with conn.transaction():
                        conn.execute(
                            "INSERT INTO philco.app_user (email, display_name, role, password_hash) "
                            "VALUES ('verify.case@example.invalid', 'Verify Probe 2', 'intern', 'probe-placeholder')"
                        )
                    raise ValueError("app_user allowed duplicate email differing only by case")
                except pg_errors.UniqueViolation:
                    pass
                raise _RollbackProbe()
        except _RollbackProbe:
            pass
        checks["app_user_case_insensitive_email_unique"] = "passed"

        conn.execute("RESET ROLE")

    # Verify append-only trigger exists on philco.audit_log
    trig = conn.execute(
        "SELECT tgenabled FROM pg_trigger t "
        "JOIN pg_class c ON c.oid = t.tgrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'philco' AND c.relname = 'audit_log' "
        "AND t.tgname = 'audit_log_no_update_delete' AND NOT t.tgisinternal"
    ).fetchone()
    if not trig or trig[0] == "D":
        raise ValueError("audit_log_no_update_delete trigger is missing or disabled")
    checks["audit_log_append_only_trigger"] = "passed"


class _RollbackProbe(Exception):
    pass


def verify(conn, rehash=False):
    checks = {}
    with conn.transaction():
        conn.execute("SET LOCAL ROLE philco_manager")
        target, expected_bytes, expected_count, expected_digest = conn.execute(
            "SELECT target_bytes,body_bytes,passage_count,content_sha256 FROM philco.dataset_release"
        ).fetchone()
        count, body_bytes = conn.execute("SELECT count(*),sum(octet_length(body)) FROM philco.passage").fetchone()
        if (count, body_bytes) != (expected_count, expected_bytes) or target - body_bytes > 2000:
            raise ValueError("Source size or passage count differs from the release manifest")
        if rehash:
            digest = hashlib.sha256()
            with conn.cursor(name="philco_rehash") as cur:
                cur.execute("SELECT body FROM philco.passage ORDER BY id")
                for (body,) in cur:
                    digest.update(body.encode("utf-8"))
                    digest.update(b"\n")
            if digest.hexdigest() != expected_digest:
                raise ValueError("Source content digest differs from the release manifest")

        monthly = conn.execute("""
            SELECT to_char(billed_date,'YYYY-MM'),count(*)
            FROM philco.invoices GROUP BY 1 ORDER BY 1
        """).fetchall()
        if [month for month, _ in monthly] != [f"2025-{month:02}" for month in range(1, 13)]:
            raise ValueError("Invoice months differ from the expected 2025 billing series")
        statuses = dict(conn.execute("SELECT status,count(*) FROM philco.invoices GROUP BY status").fetchall())
        if set(statuses) != {"paid", "pending", "overdue"}:
            raise ValueError("Invoice status coverage is incomplete")
        if conn.execute("""
            SELECT count(*) FROM philco.clients c
            JOIN (SELECT client_id,sum(amount_billed_usd) total FROM philco.invoices
                  WHERE billed_date BETWEEN DATE '2025-01-01' AND DATE '2025-12-31' GROUP BY client_id) i
              ON c.id=i.client_id
            WHERE c.billed_ytd_usd<>i.total
        """).fetchone()[0]:
            raise ValueError("Client YTD balances do not reconcile")
        physical = conn.execute("""
            SELECT sum(pg_total_relation_size(c.oid))
            FROM pg_class c JOIN pg_namespace s ON s.oid=c.relnamespace
            WHERE s.nspname='philco' AND c.relkind='r'
        """).fetchone()[0]
        conn.execute("RESET ROLE")
    checks["dataset_and_billing_reconciliation"] = "passed"

    _verify_app_login_restrictions(conn, checks)

    relationships = (
        ("philco_manager", "T-000003", True),
        ("philco_hr", "T-000017", True),
        ("philco_hr", "T-000003", False),
        ("philco_intern", "T-000001", True),
        ("philco_intern", "T-000017", False),
    )
    for group, task, expected in relationships:
        with conn.transaction():
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(group)))
            matches = conn.execute("SELECT EXISTS(SELECT FROM philco.passage WHERE task_id=%s)", (task,)).fetchone()[0]
            if matches is not expected:
                raise ValueError(f"Unexpected source visibility for {group}")
            if group == "philco_hr":
                can_read_money = conn.execute(
                    "SELECT has_column_privilege(current_user,'philco.clients','retainer_usd','SELECT')"
                    " OR has_column_privilege(current_user,'philco.clients','billed_ytd_usd','SELECT')"
                ).fetchone()[0]
                if can_read_money:
                    raise ValueError("HR has unexpected access to client money columns")
            if group in ("philco_hr", "philco_intern"):
                _expect_privilege_error(
                    conn,
                    "SELECT hourly_rate_usd FROM philco.tasks LIMIT 1",
                    label=f"{group} SELECT hourly_rate_usd",
                )
                row = conn.execute(f"SELECT {NON_MANAGER_TASK_COLUMNS} FROM philco.tasks LIMIT 1").fetchone()
                if row is None:
                    raise ValueError(f"{group} could not read allowed task columns")
                _expect_privilege_error(
                    conn,
                    "SELECT count(*) FROM philco.audit_log",
                    label=f"{group} SELECT audit_log",
                )
            else:
                row = conn.execute("SELECT hourly_rate_usd FROM philco.tasks LIMIT 1").fetchone()
                if row is None:
                    raise ValueError("philco_manager could not read hourly_rate_usd")
                conn.execute("SELECT count(*) FROM philco.audit_log").fetchone()
            conn.execute("RESET ROLE")
    checks["role_visibility_and_hourly_rate_restrictions"] = "passed"
    checks["audit_log_select_rbac"] = "passed"

    with conn.transaction():
        conn.execute("SET LOCAL ROLE philco_intern")
        result = conn.execute("""
            SELECT task_id FROM philco.passage
            WHERE search_vector @@ websearch_to_tsquery('english','"blue lantern exhibit provenance"')
              AND task_id='T-000001'
            LIMIT 1
        """).fetchone()
        if not result:
            raise ValueError("Intern lexical retrieval lost its expected synthetic citation")
        conn.execute("RESET ROLE")
    checks["intern_lexical_retrieval"] = "passed"

    # Verify 006_task_status.sql policy, trigger, and per-role transition guards
    pol = conn.execute(
        "SELECT policyname FROM pg_policies "
        "WHERE schemaname='philco' AND tablename='tasks' AND policyname='task_update'"
    ).fetchone()
    trig = conn.execute(
        "SELECT tgenabled FROM pg_trigger t "
        "JOIN pg_class c ON c.oid = t.tgrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'philco' AND c.relname = 'tasks' "
        "AND t.tgname = 'task_status_update_guard' AND NOT t.tgisinternal"
    ).fetchone()
    if not pol or not trig or trig[0] == "D":
        raise ValueError("task_update policy or task_status_update_guard trigger is missing/disabled")

    try:
        with conn.transaction():
            conn.execute("SET LOCAL ROLE philco_intern")
            _expect_privilege_error(
                conn,
                "UPDATE philco.tasks SET title = 'tampered' WHERE id = 'T-000001'",
                label="intern UPDATE title",
            )
            _expect_privilege_error(
                conn,
                "UPDATE philco.tasks SET status = 'approved' WHERE id = 'T-000001'",
                label="intern UPDATE status=approved",
            )
            invisible_updated = conn.execute(
                "UPDATE philco.tasks SET status = 'in_progress' WHERE id = 'T-000017' RETURNING id"
            ).fetchone()
            if invisible_updated is not None:
                raise ValueError("Intern updated a non-visible HR task")
            raise _RollbackProbe()
    except _RollbackProbe:
        pass

    try:
        with conn.transaction():
            conn.execute("SET LOCAL ROLE philco_manager")
            mgr_updated = conn.execute(
                "UPDATE philco.tasks SET status = 'approved' WHERE id = 'T-000003' RETURNING id"
            ).fetchone()
            if mgr_updated is None:
                raise ValueError("Manager could not update task status")
            raise _RollbackProbe()
    except _RollbackProbe:
        pass
    checks["task_status_update_guards"] = "passed"

    return {
        "logical_source_bytes": body_bytes, "target_bytes": target,
        "philco_table_and_index_bytes": int(physical), "passages": count,
        "invoice_months": len(monthly), "invoice_status_counts": statuses,
        "access_and_lexical_checks": "passed",
        "verify_checks": checks,
    }


def install(conn, target):
    print("1/4 Create schema and load relational fixtures", flush=True)
    if conn.info.server_version < 160000:
        raise ValueError("PostgreSQL 16 or newer is required")
    conn.execute("SET LOCAL lock_timeout='10s'")
    conn.execute("SET LOCAL statement_timeout='30min'")
    conn.execute("SELECT pg_advisory_xact_lock(845742001)")
    if conn.execute("SELECT to_regnamespace('philco') IS NOT NULL").fetchone()[0]:
        raise ValueError("Schema philco already exists. Use verify or install into a fresh database.")
    for file in ("001_schema.sql", "002_fixtures.sql"):
        conn.execute((SQL / file).read_text(encoding="utf-8"), prepare=False)
    print("2/4 Generate source passages and stream them through COPY", flush=True)
    load_passages(conn, target)
    print("3/4 Build indexes, reader policies and app hardening", flush=True)
    conn.execute((SQL / "003_indexes_access.sql").read_text(encoding="utf-8"), prepare=False)
    ensure_app_role(conn)
    for app_sql in ("005_app.sql", "006_task_status.sql"):
        conn.execute((SQL / app_sql).read_text(encoding="utf-8"), prepare=False)
    print("4/4 Verify billing, source volume, access policy and retrieval", flush=True)
    return verify(conn)


def migrate(conn):
    with conn.transaction():
        conn.execute("SET LOCAL lock_timeout='10s'")
        conn.execute("SET LOCAL statement_timeout='30min'")
        conn.execute("SELECT pg_advisory_xact_lock(845742001)")
        if not conn.execute("SELECT to_regnamespace('philco') IS NOT NULL").fetchone()[0]:
            raise ValueError("Schema philco does not exist. Run install first.")
        before_counts = capture_role_counts(conn)
        ensure_app_role(conn)
        for app_sql in ("005_app.sql", "006_task_status.sql"):
            conn.execute((SQL / app_sql).read_text(encoding="utf-8"), prepare=False)
        after_counts = capture_role_counts(conn)
        for group in GROUPS:
            for table in COUNTED_TABLES:
                b_cnt = before_counts[group][table]
                a_cnt = after_counts[group][table]
                if b_cnt != a_cnt:
                    raise ValueError(
                        f"Policy change altered row count for {group} on philco.{table}: "
                        f"before={b_cnt}, after={a_cnt}"
                    )
    result = verify(conn)
    result["migration"] = "005_app.sql"
    result["role_counts_before"] = before_counts
    result["role_counts_after"] = after_counts
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("install")
    provision.add_argument("--mb", type=int, default=500, help="Decimal MB of UTF-8 source text")
    commands.add_parser("migrate")
    check = commands.add_parser("verify")
    check.add_argument("--rehash", action="store_true", help="Re-read and verify every source text digest")
    args = parser.parse_args()
    if args.command == "install" and not 1 <= args.mb <= 500:
        parser.error("--mb must be between 1 and 500")
    start = monotonic()
    try:
        with connect() as conn:
            if args.command == "install":
                result = install(conn, args.mb * 1_000_000)
            elif args.command == "migrate":
                result = migrate(conn)
            else:
                conn.execute("SET LOCAL statement_timeout='30min'")
                result = verify(conn, args.rehash)
    except psycopg.Error as exc:
        raise SystemExit(f"PostgreSQL rejected the operation ({exc.sqlstate}): {exc.diag.message_primary}") from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    result["elapsed_seconds"] = round(monotonic() - start, 1)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
