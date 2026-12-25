"""Role-scoped SQL, lexical, vector and hybrid retrieval for Philco."""

import argparse
import json
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from corpus import KINDS
from setup import connect

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
VECTOR_SQL = Path(__file__).resolve().parent / "sql" / "004_vector.sql"
FILTER = """
    (%(task)s::text IS NULL OR p.task_id=%(task)s)
    AND (%(kind)s::text IS NULL OR p.kind=%(kind)s)
"""
RESULT_FIELDS = """
    p.id,p.task_id,p.section,p.kind,p.title,p.body,
    'philco:task:' || p.task_id || '#section-' || p.section AS citation
"""


def language_model(download):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        raise ValueError("Install sentence-transformers for semantic retrieval. See the setup guide.") from None
    return SentenceTransformer(MODEL, revision=REVISION, local_files_only=not download, trust_remote_code=False)


def vector_text(values):
    return "[" + ",".join(format(float(value), ".8g") for value in values) + "]"


def index(conn, args):
    if not conn.execute("SELECT pg_try_advisory_lock(845742002)").fetchone()[0]:
        raise ValueError("Another Philco semantic index process is running")
    conn.execute(VECTOR_SQL.read_text(encoding="utf-8"), prepare=False)
    conn.commit()
    model = language_model(args.download_model)
    inserted = last_id = 0
    while args.max_chunks is None or inserted < args.max_chunks:
        batch_count = min(args.batch_size, args.max_chunks - inserted) if args.max_chunks else args.batch_size
        rows = conn.execute("""
            SELECT p.id,p.title,p.body FROM philco.passage p
            WHERE p.id>%s AND NOT EXISTS (
                SELECT FROM philco.embedding e WHERE e.passage_id=p.id
            )
            ORDER BY p.id LIMIT %s
        """, (last_id, batch_count)).fetchall()
        if not rows:
            break
        texts = [f"{title}\n{body}" for _, title, body in rows]
        values = model.encode(texts, normalize_embeddings=True, batch_size=batch_count, show_progress_bar=False)
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO philco.embedding (passage_id,model_revision,embedding) VALUES (%s,%s,%s::public.vector)",
                ((row[0], REVISION, vector_text(vector)) for row, vector in zip(rows, values, strict=True)),
            )
        conn.commit()
        last_id = rows[-1][0]
        inserted += len(rows)
        if inserted % (args.batch_size * 25) == 0:
            print(f"Embedded {inserted} passages", flush=True)
    if args.hnsw:
        conn.execute("""
            CREATE INDEX IF NOT EXISTS embedding_cosine_idx ON philco.embedding
            USING hnsw (embedding public.vector_cosine_ops)
        """)
    conn.execute("ANALYZE philco.embedding")
    total = conn.execute("SELECT count(*) FROM philco.passage").fetchone()[0]
    indexed = conn.execute("SELECT count(*) FROM philco.embedding WHERE model_revision=%s", (REVISION,)).fetchone()[0]
    return {"added": inserted, "embedded": indexed, "total_passages": total, "model": MODEL, "revision": REVISION}


def lexical(cur, args, limit):
    return cur.execute(f"""
        WITH query AS (SELECT websearch_to_tsquery('english',%(query)s) AS terms)
        SELECT {RESULT_FIELDS}, ts_rank_cd(p.search_vector, query.terms) AS score
        FROM philco.passage p CROSS JOIN query
        WHERE p.search_vector @@ query.terms AND {FILTER}
        ORDER BY score DESC,p.id LIMIT %(limit)s
    """, {"query": args.query, "task": args.task, "kind": args.kind, "limit": limit}).fetchall()


def _parse_pgvector_version(ver_str):
    parts = []
    for part in (ver_str or "").split(".")[:3]:
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def vector(cur, args, limit):
    ready = cur.execute("SELECT to_regclass('philco.embedding') AS name").fetchone()["name"]
    if ready is None:
        raise ValueError("Build the optional semantic index before using vector or hybrid mode")
    model = language_model(False)
    embedding = vector_text(model.encode(args.query, normalize_embeddings=True))
    if args.exact:
        cur.execute("SET LOCAL enable_indexscan=off")
    else:
        ext_row = cur.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
        ext_ver = ext_row["extversion"] if ext_row else "0.0.0"
        if _parse_pgvector_version(ext_ver) >= (0, 8, 0):
            cur.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
            cur.execute("SET LOCAL hnsw.max_scan_tuples = 20000")
        else:
            print(
                f"Warning: pgvector {ext_ver} is below 0.8.0; falling back to --exact.",
                file=sys.stderr,
            )
            cur.execute("SET LOCAL enable_indexscan=off")
    return cur.execute(f"""
        SELECT {RESULT_FIELDS},1-(e.embedding OPERATOR(public.<=>) %(embedding)s::public.vector) AS score
        FROM philco.embedding e JOIN philco.passage p ON p.id=e.passage_id
        WHERE e.model_revision=%(revision)s AND {FILTER}
        ORDER BY e.embedding OPERATOR(public.<=>) %(embedding)s::public.vector
        LIMIT %(limit)s
    """, {"embedding": embedding, "revision": REVISION, "task": args.task,
          "kind": args.kind, "limit": limit}).fetchall()


def reciprocal_rank(lists, limit):
    found = {}
    scores = {}
    for results in lists:
        for rank, row in enumerate(results, 1):
            key = row["id"]
            found[key] = row
            scores[key] = scores.get(key, 0.0) + 1 / (60 + rank)
    order = sorted(found, key=lambda key: (-scores[key], key))
    return [dict(found[key], score=scores[key]) for key in order[:limit]]


def search(cur, args):
    if args.mode == "lexical":
        return lexical(cur, args, args.limit)
    if args.mode == "vector":
        return vector(cur, args, args.limit)
    pool = 4 * args.limit
    return reciprocal_rank((lexical(cur, args, pool), vector(cur, args, pool)), args.limit)


def expand(cur, args):
    task = cur.execute(
        "SELECT id,matter_id,title,team,status,assignee,due,summary,steps FROM philco.tasks WHERE id=%s",
        (args.task,),
    ).fetchone()
    if task is None:
        return {"task": None, "passages": [], "messages": []}
    nearby = cur.execute(f"""
        SELECT {RESULT_FIELDS} FROM philco.passage p
        WHERE p.task_id=%s AND p.section BETWEEN %s AND %s ORDER BY p.section
    """, (args.task, max(1, args.section-args.radius), args.section+args.radius)).fetchall()
    messages = cur.execute("""
        SELECT id,subject,thread FROM philco.messages WHERE task_id=%s
        ORDER BY sent_at DESC LIMIT 5
    """, (args.task,)).fetchall()
    return {"task": task, "passages": nearby, "messages": messages}


def knowledge(cur, args):
    return cur.execute("""
        WITH records AS (
            SELECT 'handbook' AS kind,id,title,summary || ' ' || steps::text AS content FROM philco.handbook
            UNION ALL SELECT 'faq',id::text,question,answer FROM philco.faqs
        )
        SELECT kind,id,title,content,'philco:' || kind || ':' || id AS citation
        FROM records
        WHERE to_tsvector('english',title || ' ' || content) @@ websearch_to_tsquery('english',%s)
        ORDER BY kind,id LIMIT %s
    """, (args.query, args.limit)).fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    embed = commands.add_parser("index")
    embed.add_argument("--download-model", action="store_true")
    embed.add_argument("--batch-size", type=int, choices=(16, 32, 64, 128), default=32)
    embed.add_argument("--max-chunks", type=int)
    embed.add_argument("--hnsw", action="store_true")
    find = commands.add_parser("search")
    find.add_argument("query")
    find.add_argument("--mode", choices=("lexical", "vector", "hybrid"), default="lexical")
    find.add_argument("--kind", choices=KINDS)
    find.add_argument("--task")
    find.add_argument("--limit", type=int, choices=range(1, 21), default=5)
    find.add_argument("--exact", action="store_true")
    find.add_argument("--role", choices=("manager", "hr", "intern"))
    context = commands.add_parser("context")
    context.add_argument("task")
    context.add_argument("--section", type=int, default=1)
    context.add_argument("--radius", type=int, choices=range(0, 6), default=1)
    context.add_argument("--role", choices=("manager", "hr", "intern"))
    handbook = commands.add_parser("knowledge")
    handbook.add_argument("query")
    handbook.add_argument("--limit", type=int, choices=range(1, 21), default=5)
    handbook.add_argument("--role", choices=("manager", "hr", "intern"))
    args = parser.parse_args()
    if args.command == "index" and args.max_chunks is not None and args.max_chunks < 1:
        parser.error("--max-chunks must be positive")
    if args.command == "context" and args.section < 1:
        parser.error("--section must be positive")
    try:
        with connect() as conn:
            if args.command == "index":
                result = index(conn, args)
            else:
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SET LOCAL statement_timeout='60s'")
                if args.role:
                    conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(f"philco_{args.role}")))
                with conn.cursor(row_factory=dict_row) as cur:
                    action = {"search": search, "context": expand, "knowledge": knowledge}[args.command]
                    result = action(cur, args)
    except psycopg.Error as exc:
        raise SystemExit(f"PostgreSQL rejected retrieval ({exc.sqlstate}): {exc.diag.message_primary}") from None
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
    print(json.dumps(result, default=str, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
