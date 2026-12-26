# Philco Legal Operations & Legacy CommerceCRM Backend — Implemented Architecture

> **Document Status**: Implemented Architecture (Philco Integration)
> **Primary Runtime**: React 19 + Vite frontend (`philco-frontend/`) + Philco FastAPI backend (`backend/philco/`, `backend/philco_main.py`) + PostgreSQL (`database/philco-postgres/`) + local Ollama (`CHAT_MODEL`, default `gemma4:e4b`).
> **Legacy Note**: The old Next.js e-commerce CRM frontend was removed and is preserved at git tag `crm-ecommerce-v1`. The legacy e-commerce FastAPI backend (`backend/api/`, `backend/policy/`, `database/ecommerce_crm.sqlite`) remains intact.
> **Core Invariants**:
> - **PEPs only enforce; all authorization decisions live in the PDP / role-scoped DB roles (deny by default).**
> - **Philco frontend (`philco-frontend/`) uses `httpOnly` cookie sessions (`credentials: 'include'`) and never bundles mock credentials or `lawFirmDataset.json` in `VITE_DATA_MODE=api` builds.**

---

## 1. Pipeline Architectures

### 1.1 Ingestion Pipeline

```mermaid
flowchart LR
    DB[(SQLite DB<br/>database/ecommerce_crm.sqlite)] --> Loader[ingestion/loader.py<br/>Extract ecom & schema docs]
    Loader --> PEP_In[policy/pep/ingestion.py<br/>Ingestion PEP]
    PEP_In <-->|Ask: role, doc_type,<br/>source_table, customer/payment guard| PDP[policy/pdp/<br/>roles + rag_rules]
    PEP_In -->|Log ALLOW / DENY<br/>skipped in --dry-run| Audit[audit/logger.py<br/>audit_logs]
    PEP_In --> Chunker[ingestion/chunker.py<br/>chunk_text + sha256 + access metadata]
    Chunker --> Diff[vectorstore/sqlite_store.py<br/>diff_rag_chunks add/change/remove/keep]
    Diff -->|--dry-run report only| OutReport([CLI / API Dry-Run JSON])
    Diff -->|--run / upsert| Embedder[llm/embedder.py<br/>Ollama nomic-embed-text:latest]
    Embedder --> Store[vectorstore/sqlite_store.py<br/>Idempotent upsert, no DELETE]
    Store --> DB
```

### 1.2 Query Pipeline

```mermaid
flowchart LR
    User([User / Philco Vite UI]) --> API[api/copilot.py / backend/philco/routes.py]
    API --> PEP_Sess[policy/pep/session.py<br/>Verify HMAC cookie / Bearer]
    PEP_Sess -->|401 if missing/invalid| User
    PEP_Sess --> PEP_In[policy/pep/input.py<br/>Input PEP]
    PEP_In <-->|Evaluate query, doc_type,<br/>SQL columns, CRM entity| PDP[policy/pdp/<br/>roles + rag_rules + sql_rules + crm_rules]
    PEP_In -->|DENY + log| Audit[audit/logger.py<br/>audit_logs]
    PEP_In -->|ALLOW| Intent[query/intent.py<br/>greeting / help / domain]
    Intent -->|domain| QPipe[query/pipeline.py]
    QPipe --> Embedder[llm/embedder.py<br/>768-dim query vector]
    Embedder --> PEP_Ret[policy/pep/retrieval.py<br/>Role doc_type & schema pre-filter]
    PEP_Ret --> VStore[vectorstore/sqlite_store.py<br/>Cosine ranking + lexical fallback]
    QPipe --> Ctx[query/context.py<br/>PDP-projected SQL + masked CRM]
    Ctx <--> PEP_Ret
    VStore --> LLM[llm/chat_client.py<br/>Ollama CHAT_MODEL / fallback]
    Ctx --> LLM
    Intent -->|conversational| LLM
    LLM --> PEP_Out[policy/pep/output.py<br/>Output PEP: fail-closed check<br/>answer, table, hits vs PDP]
    VStore --> PEP_Out
    Ctx --> PEP_Out
    PEP_Out <-->|evaluate_rag_output| PDP
    PEP_Out -->|Log ALLOW / DENY| Audit
    PEP_Out --> User
```

---

## 2. Component Responsibilities, Inputs & Outputs

| Layer / Package | Module | Responsibility | Inputs | Outputs |
| :--- | :--- | :--- | :--- | :--- |
| **Domain Config** (`backend/domain/`, `domains/`) | `schema.py`, `loader.py`, `domains/ecommerce.yaml`, `domains/law_firm.example.yaml` | Loads & validates domain config (`DOMAIN_CONFIG`, default `domains/ecommerce.yaml`) driving PDP roles/rules, SQL templates/routing, and table-driven ingestion. | YAML/JSON domain config file + `DOMAIN_CONFIG` env var | Validated `DomainConfig` (or startup `DomainConfigError`) |
| **API Routers** (`backend/api/`) | `auth.py`, `rbac.py`, `copilot.py`, `dashboard.py`, `deals.py`, `pipelines.py`, `leads.py`, `contacts.py`, `accounts.py`, `activities.py`, `products.py`, `quotes.py`, `attributes.py` | HTTP request parsing, status codes (`401`/`403`/`404`/`400`), session & PEP enforcement, delegating to repositories and pipelines. | FastAPI `Request`, cookies/headers, path/query/JSON body | JSON responses for all 46 routes |
| **App Bootstrap** | `backend/main.py` | FastAPI app initialization, restricted `FRONTEND_ORIGIN` CORS middleware, startup secret validation (`RBAC_SESSION_SECRET`), and router registration. | Env config (`.env` loaded via `python-dotenv`) | Configured `FastAPI` ASGI `app` |
| **PDP (Policy Decision Point)** (`backend/policy/pdp/`) | `roles.py` | Canonical role lattice (`intern < analyst < manager`), PIN-safe `ROLE_PROFILES`, backend-only `.env` PIN lookup (`get_demo_pin`), `ALLOW_DEMO_SWITCH`, `RBAC_SESSION_SECRET` validation (`>= 32` bytes). | `role`, environment vars | Validated role, role profile, `PolicyDecision` |
| **PDP** | `rag_rules.py` | `RAG_DOC_TYPES_BY_ROLE`, `SCHEMA_RELATIONS_BY_ROLE`, `RESTRICTED_TOPIC_RULES`, `OUTPUT_RESTRICTED_PATTERNS`, `CRM_OUTPUT_TABLE_RULES`, `CUSTOMER_PAYMENT_SOURCE_TABLES`, `evaluate_rag_access`, `evaluate_rag_output`, `evaluate_ingestion_document`. | `role`, query text, output payload, `(doc_type, source_table)` | `PolicyDecision(allowed, reason, allowed_doc_types, allowed_schema_relations)` |
| **PDP** | `sql_rules.py` | Sole source of truth for allowlisted `SQL_ACCESS_RULES` and per-role projected columns (`evaluate_sql_access`). | `role`, `query_id` | `PolicyDecision(allowed, resource, projected_columns, reason)` |
| **PDP** | `crm_rules.py` | Deny-by-default CRUD permissions across CRM/catalog resources (`deals`, `leads`, `contacts`, `accounts`, `activities`, `quotes`, `pipelines`, `attributes`, `products`, `dashboard`, `search`, `audit_logs`, `rbac_matrix`, `rag_reindex`). | `role`, `resource`, `action` | `PolicyDecision(allowed, reason)` |
| **PEP (Policy Enforcement Point)** (`backend/policy/pep/`) | `session.py` | Verifies `crm_rbac_session` `HttpOnly` HMAC cookie / Bearer token (`401` fail-closed), server-side single-use CAPTCHA store (`TTL = 300s`), `ALLOW_DEMO_SWITCH` gate for `quick_switch`. | `Authorization` header / cookie, credentials, CAPTCHA challenge/answer | Verified session dict or `401`/`403` error + audit log |
| **PEP** | `ingestion.py` | Enforces manager-only ingestion, rejects customer/payment data targeting `intern`-accessible `doc_type`s via PDP, attaches `metadata["access"]`. | Raw DB documents, `role`, `audit` flag | Authorized documents with `metadata["access"]` (or `PermissionError`) |
| **PEP** | `input.py` | Enforces PDP decisions on CRM mutations/reads, `/api/copilot/sql`, `/api/rag/search`, and `/api/health`; routes SQL/RAG search outputs through Output PEP. | Session user, query params, `query_id` | Authorized response or `403 DENY` payload + audit event |
| **PEP** | `retrieval.py` | Executes PDP-projected SQL (`execute_projected_sql`) and role-pre-filtered vector retrieval (`retrieve_scoped_chunks`). | `PolicyDecision`, query args | Projected SQL rows / allowed vector chunks |
| **PEP** | `output.py` | Fail-closed Output PEP validating `answer`, `table`, and `hits` against `evaluate_rag_output`; blocks and clears payload if a violation or exception occurs. | `role`, response payload | Verified payload or blocked `DENY` payload (`allowed=False`, `table=None`, `hits=[]`) |
| **Ingestion** (`backend/ingestion/`) | `loader.py` | Extracts documents from SQLite e-commerce tables (`ecom_products`, `ecom_inventory`, `ecom_promotions`, `ecom_customers`, `ecom_payments`), `v_monthly_revenue_trend`, and RBAC `schema` summary. | SQLite connection (`db/client.py`) | Normalized source document dicts |
| **Ingestion** | `chunker.py` | Ported deterministic `chunk_text` (boundary-preserving overlapping chunks), `chunk_documents`, and SHA-256 `compute_content_hash` (no PostgreSQL). | Authorized tagged documents | Chunk records ready for diff/upsert |
| **Ingestion** | `pipeline.py` | Runs `loader -> ingestion PEP -> chunker -> diff_rag_chunks -> (--dry-run | upsert_rag_chunks -> embedder)` via `run_ingestion` and CLI (`--dry-run` / `--run` / `--force` / `--db`). | `role`, `dry_run`, `force_embed` | Diff/indexing summary (`per_doc_type`, `totals`, `embedded_now`, `skipped_unchanged`) |
| **Query** (`backend/query/`) | `intent.py` | Deterministic intent router (`greeting`, `thanks`, `farewell`, `ack`, `help`, `domain`) and role capability hints. | `question`, `role` | `intent` label and optional help reply |
| **Query** | `context.py` | `SQL_TEMPLATES` FROM/WHERE/column-expression map, `build_projected_sql_with_params` (including `analyst` `order_date` override), PDP-checked & PII-masked `query_crm_context_for_question`, data-driven partial-month detection (`is_newest_month_partial`), `forecast_metrics` resolution, and `synthesize_natural_answer`. | `role`, `question`, projected columns | `table_data`, masked `crm_summary`, fallback answer |
| **Query** | `forecast.py` | Pure-Python baseline forecasting (`forecast_next_months`: 50/50 linear trend + 3-month trailing mean, `>= 4` complete months, horizon capped at 3) and `is_newest_month_partial`. | Complete-month numeric series, `horizon` | Baseline forecast, low/high range, trend %/month |
| **Query** | `pipeline.py` | Single core async generator (`_run_pipeline`) with two thin wrappers: `enforce_rag_ask` (returns the final Output-PEP-verified `/api/copilot/ask` payload) and `enforce_rag_ask_stream` (serializes internal `meta`/`final` yields into NDJSON `meta -> answer -> done` or `error` events). Orchestrates Input PEP -> role-safe answer cache -> intent -> (Forecast flow or Vector Search + SQL/CRM Context -> deterministic fast lookup or `ask_gemma_llm`/fallback) -> `grounding.py` number check -> Output PEP (`enforce_output_policy`) -> `blocks.py` (`blocks`). | `role`, `question`, `doc_type`, `top_k`, `history` | Output-PEP-verified `/api/copilot/ask` JSON or NDJSON stream |
| **Query** | `cache.py` | In-memory thread-safe TTL caches: `QUESTION_EMBED_CACHE` (10 min, max 256) and role-safe `ANSWER_CACHE` (5 min, max 128; excludes denials, forecasts, fallbacks, number-check-replaced, and date-dependent/partial-month queries; Output PEP re-runs on every hit). | Cache keys + values | Cached embeddings or Output-PEP-checked payloads |
| **Query** | `grounding.py` | Deterministic number-grounding check (`check_number_grounding`, `apply_number_grounding`) and PDP-safe `provenance` builder (`query_id`, `columns`, `row_count`, `chunks`, `number_check`) controlled by `NUMBER_CHECK_MODE` (`replace`/`warn`/`off`). | Model answer, `table_data`, `computed_facts`, `forecast`, `hits` | Verified or replaced answer, `Number check` step, `provenance` |
| **Query** | `blocks.py` | Deterministic UI block builder & validator (`build_blocks`, `validate_blocks`, `attach_blocks_to_payload`) producing `metric`, `line_chart` (with optional `low`/`high` forecast range band), `bar_chart`, `notice`, and `table` blocks strictly from Output-PEP-checked `ALLOW` tables (`blocks=[]` on `DENY` or validation failure). Chart columns and titles follow the question (`choose_chart_column`) or active forecast metric (`value_column`, `scope_label`). | Output-PEP-checked `table_data`, optional `forecast`, `value_column`, `scope_label` | Validated `blocks` list for `/ask` and `/ask-stream` `meta` |
| **LLM** (`backend/llm/`) | `embedder.py` | Shared Ollama `/api/embed` client (`nomic-embed-text:latest`, 768-dim L2-normalized) with `trust_env=False` for loopback URLs. | `texts` (sync or async) | Normalized `np.ndarray` `(N, 768)` |
| **LLM** | `chat_client.py` | Shared Ollama `/api/chat` client (configurable via `CHAT_MODEL`, default `gemma4:e4b`, `think=False`, `keep_alive="15m"`, `CHAT_TIMEOUT_SECONDS=90`, `CHAT_MAX_TOKENS=150`) with loopback proxy bypass. | `role`, `question`, `history`, `context_summary` | `(answer_text, model_used)` |
| **Vector Store** (`backend/vectorstore/`) | `sqlite_store.py` | `diff_rag_chunks`, non-deleting `upsert_rag_chunks`, `index_rag_chunks`, role-filtered `vector_search` (cosine + lexical tie-break + offline lexical fallback). | Query text / candidate chunks | Diff report, upsert counts, ranked `hits` |
| **Audit** (`backend/audit/`) | `logger.py` | Append-only `log_audit_event` (truncating `request_detail` to 1,000 chars) and manager-only `list_recent_audit_logs`. | Event metadata | Inserted `audit_id` / audit rows |
| **CRM & DB** (`backend/crm/`, `backend/db/`) | `crm/repositories.py`, `db/client.py`, `db/seed.py` | Sole WAL SQLite factory (`CRM_DB_PATH`-aware), CRM CRUD/dashboard queries, and role-based PII masking (`mask_email`, `mask_phone`, `mask_text_pii`, `mask_activity`, etc.). | SQLite queries, caller `role` | Role-masked CRM records and dashboard KPIs |
| **Philco Frontend** (`philco-frontend/`) | `src/App.tsx`, `src/services/*`, `src/components/*` | Vite + React 19 + Tailwind v4 UI, cookie-based session auth, role-scoped workspace views, and Philco Copilot panel. | User actions, `HttpOnly` session cookie (`philco_session`) | HTTP calls to `/api/philco/*` |
| **Philco API** (`backend/philco/`) | `routes.py`, `copilot.py`, `mapping.py`, `audit.py`, `security.py`, `db.py` | Role-scoped PostgreSQL queries, grounded Copilot intent router, append-only audit log, and billing summary. | FastAPI `Request`, `philco_session` cookie | JSON responses under `/api/philco/*` |

---

## 3. Repository Directory Structure

```text
crm/
├── .env.example                      # Required/optional env template
├── .gitignore                        # Ignores __pycache__/, *.pyc, *.sqlite-wal, *.sqlite-shm, .env*
├── AGENTS.md                         # Agent guidance
├── README.md                         # Setup, PostgreSQL, seed, run, test & smoke
├── architecture.md                   # Implemented architecture specification
├── package.json                      # Root scripts (dev, dev:api, dev:web, build, smoke)
├── philco-frontend/                  # Active Vite + React 19 + TypeScript Philco frontend
├── scripts/
│   ├── dev.mjs                       # Legacy backend dev script
│   ├── dev-philco.mjs                # Spawns uvicorn backend.philco_main:app + philco-frontend
│   └── smoke-philco.mjs              # End-to-end API & RBAC smoke test
├── agents/                           # Workload AGENT.md registry aligned to refactored modules
├── database/
│   ├── philco-postgres/              # PostgreSQL schema, setup, and synthetic legal ops corpus
│   ├── README.md
│   ├── diagnostics.py
│   ├── ecommerce_crm.sqlite          # Legacy WAL SQLite DB (24 tables, 3 views, 164+ rag_chunks)
│   └── schema.sql
├── data/                             # Legacy unused SQLite artifacts kept on disk but untracked in git
├── backend/
│   ├── __init__.py
│   ├── main.py                       # App setup, RESTRICTED CORS, startup secret check, router registration
│   ├── requirements.txt              # Includes fastapi, uvicorn, pydantic, httpx, python-dotenv, numpy
│   ├── api/                          # 13 FastAPI routers (46 routes total)
│   ├── audit/                        # logger.py (append-only audit_logs)
│   ├── crm/                          # repositories.py (CRM CRUD + PII/cost masking)
│   ├── db/                           # client.py (sole SQLite factory + CRM_DB_PATH) & seed.py
│   ├── ingestion/                    # loader.py, chunker.py, pipeline.py
│   ├── llm/                          # embedder.py & chat_client.py
│   ├── policy/
│   │   ├── pdp/                      # roles.py, rag_rules.py, sql_rules.py, crm_rules.py
│   │   └── pep/                      # session.py, ingestion.py, input.py, retrieval.py, output.py
│   ├── query/                        # intent.py, context.py, pipeline.py
│   ├── vectorstore/                  # sqlite_store.py (diff, non-deleting upsert, vector search)
│   └── tests/                        # test_security_phase2.py, test_output_pep.py, test_ingestion.py
└── src/                              # Next.js 16 App Router frontend
```

---

## 4. Implemented API Access Controls (47 Routes)

- **Public Routes (`4`)**:
  - `GET /api/health` — returns SQLite/Ollama/PEP readiness without secrets or PII.
  - `GET /api/auth/captcha` — generates single-use CAPTCHA image token with server-side answer storage (`TTL = 300s`).
  - `POST /api/auth/verify` — validates role + `.env` PIN + CAPTCHA (`quick_switch=true` requires `ALLOW_DEMO_SWITCH=true`, else `403`); issues `HttpOnly` `crm_rbac_session` cookie + Bearer token.
  - `DELETE /api/auth/verify` — clears session cookie.
- **Session-Authenticated Routes (`43`)** — fail closed with `401` when session is missing/invalid:
  - **All Authenticated Roles (`intern`, `analyst`, `manager`)**: `GET /api/auth/session`, `GET /api/rbac/matrix` (PIN-free), `POST /api/copilot/ask`, `POST /api/copilot/ask-stream`, `POST /api/rag/search`, `POST /api/copilot/sql`, `GET /api/dashboard` (`gross_profit` nulled & emails masked for `intern`), `GET /api/search`, `GET /api/deals`, `GET /api/deals/{deal_id}` (`quotes` omitted/empty for `intern`), `GET /api/pipelines`, `GET /api/leads`, `GET /api/contacts`, `GET /api/accounts`, `GET /api/activities` (PII masked in notes/descriptions), `GET /api/products` (`unit_cost` nulled for `intern`), `GET /api/attributes`.
  - **`analyst` + `manager` (`403` for `intern`)**: `GET /api/quotes`, `POST/PATCH /api/deals`, `POST/PATCH /api/leads`, `POST /api/leads/{lead_id}/convert`, `POST /api/accounts`, `POST/PATCH /api/activities`, `POST/PATCH /api/quotes` (all write responses mask PII by caller role).
  - **`manager` only (`403` for `intern`/`analyst`)**: `GET /api/rbac/audit-logs`, `POST /api/rag/reindex`, `DELETE /api/deals/{deal_id}`, `POST/PATCH /api/pipelines`, `DELETE /api/leads/{lead_id}`, `POST/PATCH/DELETE /api/contacts*`, `DELETE /api/accounts/{account_id}`, `DELETE /api/activities/{activity_id}`, `POST /api/products`, `DELETE /api/quotes/{quote_id}`, `POST/DELETE /api/attributes`.

---

## 5. Known Limitations & Operational Boundaries

1. **Pattern-Based Output PEP**: `backend/policy/pep/output.py` (`evaluate_rag_output` in `backend/policy/pdp/rag_rules.py`) blocks restricted responses using PDP table-column allowlists, RAG `doc_type`/`source_table` checks, PII regexes (emails and phone numbers), and explicit `OUTPUT_RESTRICTED_PATTERNS`. It is not a semantic classifier, so rephrased prose that leaks sensitive facts without matching PII formats, column names, or restricted keywords will not be caught by regex scanning alone.
2. **CRM Tables Are Not Ingested into `rag_chunks`**: Operational CRM tables (`deals`, `leads`, `contacts`, `accounts`, `activities`, `quotes`) are excluded from RAG ingestion (`backend/ingestion/loader.py`) and instead queried live through `query_crm_context_for_question` with PDP resource checks and PII masking.
3. **Removed Database Records Keep Old Chunks**: `upsert_rag_chunks` never executes `DELETE FROM rag_chunks`. If source rows are removed from e-commerce tables later, their previously indexed chunks stay in `rag_chunks` (reported under `remove` in `--dry-run`) until cleaned up manually.
4. **Local Ollama Dependency & Offline Fallback**: If local Ollama (`127.0.0.1:11434`) is unavailable, `vector_search` degrades to lexical token scoring and `enforce_rag_ask` degrades to `synthesize_natural_answer` (both still gated by Input PEP and Output PEP).
5. **Test Database Isolation**: Automated tests (`backend/tests/*.py`) always clone `database/ecommerce_crm.sqlite` to a temporary directory via `CRM_DB_PATH` so the repository SQLite file is never modified by test runs.

### Planned Roadmap TODOs (Out of Scope for Current Domain-Config Milestone)

- **TODO — Forecasting**: Add declarative time-series forecasting metrics/horizons (using `DomainConfig.metrics` value/time/dimension definitions) without mixing forecasted estimates into audited historical SQL totals.
- **TODO — Row-Level Security (RLS)**: Add tenant/owner/territory row-filter predicates in `DomainConfig` and enforce them as bound `?` SQL parameters inside `policy/pep/retrieval.py` and CRM repositories (CRM screens/routes still use coarse role permissions today).
