"""Install and verify an isolated, synthetic Philco PostgreSQL dataset."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from time import monotonic

import psycopg

from corpus import AS_OF, VERSION, passages

SQL = Path(__file__).resolve().parent / "sql"
GROUPS = ("philco_manager", "philco_hr", "philco_intern")


def connect():
    dsn = os.environ.get("PHILCO_DATABASE_URL")
    if not dsn:
        raise SystemExit("Set PHILCO_DATABASE_URL using the developer's PostgreSQL connection settings.")
    try:
        return psycopg.connect(dsn, connect_timeout=8)
    except psycopg.OperationalError:
        raise SystemExit("PostgreSQL connection failed. Check the host, database and credentials.") from None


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


def verify(conn, rehash=False):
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

    relationships = (
        ("philco_manager", "T-000003", True),
        ("philco_hr", "T-000017", True),
        ("philco_hr", "T-000003", False),
        ("philco_intern", "T-000001", True),
        ("philco_intern", "T-000017", False),
    )
    for group, task, expected in relationships:
        with conn.transaction():
            conn.execute(psycopg.sql.SQL("SET LOCAL ROLE {}").format(psycopg.sql.Identifier(group)))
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
            conn.execute("RESET ROLE")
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
    physical = conn.execute("""
        SELECT sum(pg_total_relation_size(c.oid))
        FROM pg_class c JOIN pg_namespace s ON s.oid=c.relnamespace
        WHERE s.nspname='philco' AND c.relkind='r'
    """).fetchone()[0]
    return {
        "logical_source_bytes": body_bytes, "target_bytes": target,
        "philco_table_and_index_bytes": int(physical), "passages": count,
        "invoice_months": len(monthly), "invoice_status_counts": statuses,
        "access_and_lexical_checks": "passed",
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
    print("3/4 Build indexes and apply reader policies", flush=True)
    conn.execute((SQL / "003_indexes_access.sql").read_text(encoding="utf-8"), prepare=False)
    print("4/4 Verify billing, source volume, access policy and retrieval", flush=True)
    return verify(conn)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("install")
    provision.add_argument("--mb", type=int, default=500, help="Decimal MB of UTF-8 source text")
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
