# Philco developer and agent setup

Run from this extracted folder with Python 3.10+, uv and PostgreSQL 16+. The default install generates 500 decimal MB of synthetic UTF-8 passage text on this machine. Allow several GB for the data, indexes and WAL. A PostgreSQL 17 trial used 1.20 GB for tables and indexes before embeddings.

## Install

For a fresh local instance use Docker Compose and PowerShell. Supply PHILCO_PG_PASSWORD through your local secret manager before running these commands. Keep the same credential with the persistent volume.

```powershell
docker compose up -d --wait --wait-timeout 120
$env:PHILCO_DATABASE_URL = 'host=127.0.0.1 port=55476 dbname=philco_dev user=philco_bootstrap'
$env:PGPASSWORD = $env:PHILCO_PG_PASSWORD
uv run --with "psycopg[binary]>=3.2,<4" python setup.py install
uv run --with "psycopg[binary]>=3.2,<4" python setup.py verify --rehash
```

For an existing server, set PHILCO_DATABASE_URL to a fresh development database and run the two Python commands. The installer needs schema creation and permission to create and assume the three reader groups. Use a dedicated cluster because PostgreSQL roles are cluster-wide. For a small trial use `install --mb 1` in a separate database.

Installation creates typed tables, loads parents before dependents, streams generated passages via COPY, indexes text, applies reader policies and verifies data before committing. Failure rolls back the installation. An existing philco schema stops installation. Use verify for an existing dataset. The reporting date is 2025-12-31. This release uses templates for load testing and retrieval exercises.

## Query the database

Provision separate application logins using your identity workflow. Grant each login one group, for example `GRANT philco_manager TO existing_manager_login;`. Replace the bootstrap connection and password with the appropriate reader credentials for SQL and copilot requests. Owners bypass row policies.

- philco_manager reads the financial and matter tables and all tasks.
- philco_hr reads HR Operations and HR-visible tasks. Select only id, name, industry, lead_partner, office and status from clients.
- philco_intern reads Task Team 1 tasks.
- Messages and handbook use explicit visibility. Linked messages, passages and embeddings also require parent task access. FAQs are shared.

Run [examples.sql](sql/examples.sql) in a manager SQL session for billing, workload and retrieval. The nine Philco tables use native dates, timestamps interpreted as UTC, numeric USD, boolean unread, JSONB content arrays and text[] visibility. Task-linked sources carry stable citations. Use the following commands with a reader connection for JSON results.

```powershell
uv run --with "psycopg[binary]>=3.2,<4" python retrieve.py search "blue lantern exhibit provenance" --task T-000001 --limit 3
uv run --with "psycopg[binary]>=3.2,<4" python retrieve.py context T-000001 --section 2 --radius 1
uv run --with "psycopg[binary]>=3.2,<4" python retrieve.py knowledge "review handoff"
```

## Optional vector and hybrid retrieval

Use pgvector in public, included in the Compose image. Run the first two commands as migration owner. The first downloads the pinned MiniLM model and processes 1,000 passages. The second resumes in committed batches and builds HNSW. Full local encoding may take hours. Use the same model cache for subsequent queries. Switch back to the scoped reader credentials before the search commands.

```powershell
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py index --download-model --max-chunks 1000
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py index --hnsw
```

```powershell
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py search "Which document version is current?" --mode vector --exact
uv run --with "psycopg[binary]>=3.2,<4" --with "sentence-transformers>=3,<6" python retrieve.py search "reviewer handoff" --mode hybrid --limit 5
```

Hybrid retrieval combines lexical and vector ranks using reciprocal rank fusion. Use --exact for selective filters. Return the retrieved text and citations to the caller's answer model. Only embedded passages contribute to vector results. [PostgreSQL text search](https://www.postgresql.org/docs/17/textsearch-controls.html) · [pgvector](https://github.com/pgvector/pgvector) · [MiniLM model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
