# CommerceCRM × Copilot-RAG

Full-stack B2B CRM, e-commerce operations platform, and RBAC-governed local AI Copilot built with **Next.js 16.5.1** (`src/`), **Python FastAPI** (`backend/`), **SQLite WAL** (`database/ecommerce_crm.sqlite`), and local **Ollama** (`nomic-embed-text:latest`, `gemma4:e4b`).

## Architecture Overview

- **Frontend (`src/`)**: Next.js App Router dashboard, CRM pipeline/deals/leads/contacts/accounts/activities/quotes/orders/RBAC pages, proxying `/api/*` requests to FastAPI (`http://127.0.0.1:8000/api/*`).
- **Backend API (`backend/api/`)**: 46 REST routes split across 13 FastAPI routers registered in [backend/main.py](backend/main.py).
- **Policy Decision Point (`backend/policy/pdp/`)**: Deny-by-default RBAC rules (`roles.py`, `rag_rules.py`, `sql_rules.py`, `crm_rules.py`) for `intern < analyst < manager`.
- **Policy Enforcement Point (`backend/policy/pep/`)**:
  - `session.py`: HMAC-SHA256 `HttpOnly` session cookies, Bearer tokens, server-side CAPTCHA store, `ALLOW_DEMO_SWITCH` gating.
  - `input.py` & `retrieval.py`: Session/RBAC gate, role-scoped vector pre-filtering, PDP-projected SQL execution, CRM masking.
  - `ingestion.py` & `output.py`: Ingestion PEP tagging `metadata["access"]` and isolating customer/payment data from `intern`; fail-closed Output PEP scanning `answer`, `table`, and `hits`.
- **Ingestion & Vector Store (`backend/ingestion/`, `backend/vectorstore/`)**: SQLite-only corpus extraction, deterministic overlapping chunking, and idempotent embedding/upserts in `rag_chunks`.

---

## Setup & Installation

- **Structured Copilot Blocks**: Responses from `POST /api/copilot/ask` and `POST /api/copilot/ask-stream` (`meta` event) include an optional `blocks` array (`metric` cards, Recharts `line_chart` / `bar_chart`, `notice`, and `table`) built deterministically in Python only from Output-PEP-approved `ALLOW` tables (`blocks` is `[]` on denials).

### 1. Environment Variables (`.env`)

Copy `.env.example` to `.env` in the repository root and configure your local values:

```powershell
Copy-Item .env.example .env
```

Required and optional variables loaded by `python-dotenv`:

| Variable | Description | Notes |
| :--- | :--- | :--- |
| `RBAC_SESSION_SECRET` | HMAC-SHA256 signing secret | **Required at startup**; must be at least 32 characters (`>= 32` bytes). |
| `DEMO_PIN_INTERN` | Backend PIN for `intern` login | Read from environment by backend only (not exposed in frontend). |
| `DEMO_PIN_ANALYST` | Backend PIN for `analyst` login | Read from environment by backend only. |
| `DEMO_PIN_MANAGER` | Backend PIN for `manager` login | Read from environment by backend only. |
| `ALLOW_DEMO_SWITCH` | Enable quick-switch role buttons | Keep `false` outside local dev (`true` reveals demo quick-switch). |
| `FRONTEND_ORIGIN` | Allowed FastAPI CORS origin(s) | Comma-separated, defaults to `http://localhost:3000`. |
| `OLLAMA_URL` | Local Ollama base URL | Defaults to `http://127.0.0.1:11434`. |
| `EMBED_MODEL` | Embedding model name | Defaults to `nomic-embed-text:latest` (768-dim). |
| `EMBED_USE_PREFIXES` | Add `search_document:` / `search_query:` prefixes | Defaults to `true` (recommended for `nomic-embed-text`). |
| `CHAT_MODEL` | Chat synthesis model name | Defaults to `gemma4:e4b`. |
| `CHAT_TIMEOUT_SECONDS` | Ollama `/api/chat` request timeout (seconds) | Defaults to `90`. |
| `CHAT_MAX_TOKENS` | Max generated tokens (`num_predict`) per reply | Defaults to `150`. |
| `FAST_LOOKUP_ENABLED` | Deterministic template answers for plain SQL analytics lookups | Defaults to `true`. |
| `CACHE_ENABLED` | In-memory question-embedding and role-safe answer TTL caches | Defaults to `true`. |
| `NUMBER_CHECK_MODE` | Number-grounding check for model answers (`replace`, `warn`, `off`) | Defaults to `replace`; replaces ungrounded figures with deterministic data. |
| `PDF_MAX_BYTES` | Max uploaded PDF size in bytes | Defaults to `26214400` (25 MiB). |
| `PDF_MAX_PAGES` | Max pages per uploaded PDF | Defaults to `200`. |
| `PDF_EXTRACT_TIMEOUT_SECONDS` | PDF extraction timeout in seconds | Defaults to `60`. |
| `PDF_OCR_ENABLED` | Enable PyMuPDF/Tesseract OCR on scanned pages | Defaults to `false`; scanned pages record `needs_ocr` + warning when disabled. |
| `PDF_EMBED_BATCH_SIZE` | Embedding batch size for PDF chunks | Defaults to `32`. |
| `TENANT_ID` | Active tenant isolation scope for RAG chunks & PDFs | Defaults to `default`. |

> **License Note:** PDF extraction uses `pymupdf`, which is AGPL-licensed.

### 2. Python Backend Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

Verify the backend imports cleanly in a fresh environment (with `RBAC_SESSION_SECRET` configured in `.env` or environment):

```powershell
python -c "import backend.main; print('backend import ok')"
```

### 3. Node Frontend Dependencies

```powershell
npm install
```

### 4. Local Ollama Setup

Install [Ollama](https://ollama.com/) and pull the two local models:

```powershell
ollama pull nomic-embed-text:latest
ollama pull gemma4:e4b
```

On CPU-only machines use `gemma4:e4b` or `gemma4:e2b`; the 12b model needs a GPU. Loopback hosts (`127.0.0.1`, `localhost`, `::1`) automatically bypass system `HTTP_PROXY`/`HTTPS_PROXY` settings in `backend/llm/`. If Ollama is stopped, vector search falls back to lexical scoring and Copilot falls back to deterministic grounded synthesis (`Output PEP` still checks every fallback reply).

---

## RAG Ingestion (SQLite `rag_chunks`)

The ingestion pipeline flows `database -> ingestion PEP -> chunker -> embedder -> rag_chunks`, tagging each chunk's `metadata_json["access"]` with `allowed_roles`, `sensitivity`, and `restricted_from_intern`. Customer and payment data are restricted by PDP so they can never enter `intern`-retrievable `doc_type` scopes. Existing chunks are **never deleted** during ingestion.

Preview changes without writing to the database (`--dry-run`):

```powershell
python -m backend.ingestion.pipeline --dry-run
```

Run idempotent ingestion (only embeds new or content-changed chunks, or updates `metadata_json`):

```powershell
python -m backend.ingestion.pipeline --run
```

Re-embed all candidate chunks explicitly (required after merging the RAG indexing/prefix update so stored vectors include `search_document:` prefixes):

### User-Uploaded PDF Ingestion

`backend/ingestion/pdf_pipeline.py` (`ingest_pdf`, `list_uploaded_documents`, `delete_uploaded_document`) ingests user-uploaded PDFs into `uploaded_documents` and `rag_chunks` (`doc_type="uploaded_pdf"`, `source_table="uploaded_documents"`):

- **Validation & Limits**: Checks `%PDF` magic bytes, rejects encrypted/password-protected PDFs, enforces `PDF_MAX_BYTES`, `PDF_MAX_PAGES`, and `PDF_EXTRACT_TIMEOUT_SECONDS`. Scanned pages without text are flagged `needs_ocr` unless `PDF_OCR_ENABLED=true` and Tesseract succeeds.
- **Layout-Aware Chunking**: `pdf_chunker.py` tracks heading hierarchy (`Section: <path>`), preserves tables whole (splitting oversized tables by row with repeated headers), and splits legal clauses deterministically.
- **Tenant & ACL Visibility**: Every retrieval (`keyword_search`, `vector_search`, in-memory mask, Retrieval PEP, Output PEP) enforces `tenant_id == TENANT_ID` and `(acl_roles == '' OR role in acl_roles OR owner_operator_id == operator_id)`. Default ACL grants access to the owner (`owner_operator_id`) and the domain's highest role.

```powershell
python -m backend.ingestion.pipeline --run --force
```

To test ingestion safely against a temporary database copy without touching `database/ecommerce_crm.sqlite`, pass `--db <path-to-temp-copy.sqlite>` (or set `CRM_DB_PATH`).

---

## Running the Application

Start both FastAPI (`:8000`) and Next.js (`:3000`) together:

```powershell
npm run dev
```

Or run them in separate terminals:

```powershell
npm run dev:backend
npm run dev:frontend
```

Open `http://localhost:3000` in your browser.

Example Copilot forecast question: `"Analyze the previous sales of electronics and predict next month"` (or `"Forecast revenue for the next 3 months"`). Forecasts use up to 12 complete months of historical data via a linear-trend + trailing-mean baseline and are indicative estimates only, not guarantees.

---

## Testing & Verification

Tests always clone `database/ecommerce_crm.sqlite` into a temporary directory via `CRM_DB_PATH` and never mutate the repository database.

```powershell
python -m unittest discover -s backend/tests -v
python -m pyflakes backend/
npm run lint
npm run build
```

---

## Known Limitations

- **Pattern-Based Output Check**: Output PEP (`backend/policy/pep/output.py` + `evaluate_rag_output`) enforces strict table-column allowlists, RAG `doc_type`/`source_table` checks, PII regexes (emails/phones), and role-specific restricted regex patterns (`OUTPUT_RESTRICTED_PATTERNS`). It is pattern-based rather than a semantic classifier, so novel paraphrasing of non-identifier text outside those patterns is not semantically flagged.
- **CRM Tables Are Not Ingested**: Transactional CRM tables (`deals`, `leads`, `contacts`, `accounts`, `activities`, `quotes`) are queried live via PDP-authorized and role-masked context helpers (`backend/query/context.py`) rather than indexed into `rag_chunks`.
- **No Automatic Deletion of Stale Chunks**: Ingestion (`upsert_rag_chunks`) is additive/updatable and preserves existing `rag_chunks` rows. If source rows are removed from SQLite later, their old chunks remain in `rag_chunks` (reported under `remove` in `--dry-run`) until manually cleaned up.
