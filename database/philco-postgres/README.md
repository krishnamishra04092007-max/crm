# Philco developer and agent setup

Run from this extracted folder with Python 3.10+, uv and PostgreSQL 16+. The default install generates 500 decimal MB of synthetic UTF-8 passage text on this machine. Allow several GB for the data, indexes and WAL. A PostgreSQL 17 trial used 1.20 GB for tables and indexes before embeddings.

## Roles & Environment Variables

**Rule:** The API connects as `philco_app` only; `philco_bootstrap` is for installs and migrations only, never for the application runtime.

- `PHILCO_DATABASE_URL`: libpq/psycopg connection string. Use `user=philco_bootstrap` for `install` / `migrate` / `index`, and `user=philco_app` for `verify`, `retrieve.py` queries, and the API.
- `PHILCO_APP_PASSWORD`: password provisioned for the `philco_app` login (required by `setup.py install` and `setup.py migrate`, read from the environment and never stored in SQL files or committed).
- `PHILCO_PG_PASSWORD`: superuser password for `philco_bootstrap` in `compose.yaml`.

## Install & Migrate

For a fresh local instance use Docker Compose and PowerShell. Supply `PHILCO_PG_PASSWORD` and `PHILCO_APP_PASSWORD` through your local secret manager before running these commands. Keep the same credentials with the persistent volume.

```powershell
docker compose up -d --wait --wait-timeout 120
$env:PHILCO_DATABASE_URL = 'host=127.0.0.1 port=55476 dbname=philco_dev user=philco_bootstrap'
$env:PGPASSWORD = $env:PHILCO_PG_PASSWORD
uv run --with "psycopg[binary]>=3.2,<4" python setup.py install
```

For a faster dev-size install and vector index:

```powershell
uv run --with "psycopg[binary]>=3.2,<4" python setup.py install --mb 20
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py index --download-model --max-chunks 20000 --hnsw
```

To upgrade an existing install idempotently inside a single transaction (verifying per-role row counts before and after):

```powershell
uv run --with "psycopg[binary]>=3.2,<4" python setup.py migrate
```

To verify as the application login (`philco_app`):

```powershell
$env:PHILCO_DATABASE_URL = 'host=127.0.0.1 port=55476 dbname=philco_dev user=philco_app'
$env:PGPASSWORD = $env:PHILCO_APP_PASSWORD
uv run --with "psycopg[binary]>=3.2,<4" python setup.py verify --rehash
```

For an existing server, set `PHILCO_DATABASE_URL` to a fresh development database and run `install` (or `migrate` on an existing `philco` schema). The installer needs schema creation and permission to create and assume `philco_app` and the three reader groups. Use a dedicated cluster because PostgreSQL roles are cluster-wide. For a small trial use `install --mb 1` in a separate database.

Installation creates typed tables, loads parents before dependents, streams generated passages via COPY, indexes text, applies reader policies and `005_app.sql` / `006_task_status.sql` hardening, and verifies data before committing. Failure rolls back the installation. An existing `philco` schema stops installation; use `migrate` or `verify` for an existing dataset. The reporting date is 2025-12-31. This release uses templates for load testing and retrieval exercises.

## Query the database

The API connects as `philco_app` (which has `INHERIT FALSE` and sees 0 rows without `SET ROLE`) and runs `SET LOCAL ROLE philco_<role>` inside every transaction:

- `philco_manager` reads the financial and matter tables, `audit_log`, and all tasks (including `hourly_rate_usd`).
- `philco_hr` reads HR-visible tasks (`'hr' = ANY(visible_to)`), excluding `hourly_rate_usd`. Select only `id, name, industry, lead_partner, office, status` from `clients`.
- `philco_intern` reads Task Team 1 tasks (`'intern' = ANY(visible_to) AND team = 'Task Team 1'`), excluding `hourly_rate_usd`.
- Messages and handbook use explicit visibility. Linked messages, passages and embeddings also require parent task access. FAQs are shared.
- `app_user` is accessible only to `philco_app` (not group roles); `audit_log` is `INSERT`-only for `philco_app` (guarded by privilege + trigger) and `SELECT`-only for `philco_manager`.

Run [examples.sql](sql/examples.sql) in a manager SQL session for billing, workload and retrieval. Use the following commands with `PHILCO_DATABASE_URL` pointing at `philco_app` and `--role` for JSON results:

```powershell
$env:PHILCO_DATABASE_URL = 'host=127.0.0.1 port=55476 dbname=philco_dev user=philco_app'
$env:PGPASSWORD = $env:PHILCO_APP_PASSWORD
uv run --with "psycopg[binary]>=3.2,<4" python retrieve.py search "blue lantern exhibit provenance" --role intern --task T-000001 --limit 3
uv run --with "psycopg[binary]>=3.2,<4" python retrieve.py context T-000001 --role intern --section 2 --radius 1
uv run --with "psycopg[binary]>=3.2,<4" python retrieve.py knowledge "review handoff" --role hr
```

## Optional vector and hybrid retrieval

Use `pgvector` in `public`, included in the Compose image. Run the first two commands as `philco_bootstrap` (migration owner). The first downloads the pinned MiniLM model and processes 20,000 passages. The second resumes in committed batches and builds HNSW. Full local encoding may take hours. Use the same model cache for subsequent queries. Switch back to `philco_app` before the search commands.

```powershell
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py index --download-model --max-chunks 20000
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py index --hnsw
```

```powershell
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py search "Which document version is current?" --role manager --mode vector --exact
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py search "reviewer handoff" --role intern --mode hybrid --limit 5
```

Hybrid retrieval combines lexical and vector ranks using reciprocal rank fusion. On pgvector >= 0.8.0, non-`--exact` vector queries set `hnsw.iterative_scan = relaxed_order` and `hnsw.max_scan_tuples = 20000` (falling back to `--exact` with a stderr warning on older pgvector). Use `--exact` for selective filters. Return the retrieved text and citations to the caller's answer model. Only embedded passages contribute to vector results. [PostgreSQL text search](https://www.postgresql.org/docs/17/textsearch-controls.html) · [pgvector](https://github.com/pgvector/pgvector) · [MiniLM model](https://huggingface.org/sentence-transformers/all-MiniLM-L6-v2)
