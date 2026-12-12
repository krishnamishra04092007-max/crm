# CommerceCRM × Copilot-RAG — Target Architecture & Refactoring Plan

> **Document Status**: Phase 1 Architecture & Security Plan (awaiting approval before Phase 2–4 code changes).  
> **Primary Runtime**: Next.js 16.5.1 frontend (`src/`) + Python FastAPI backend (`backend/`) + SQLite WAL store (`database/ecommerce_crm.sqlite`) + local Ollama (`nomic-embed-text:latest`, `gemma4:12b`).  
> **Non-Negotiable Invariants**:
> - **PEPs only enforce; all authorization decisions live in the PDP (deny by default).**
> - **Sole vector & relational store**: `rag_chunks` inside `database/ecommerce_crm.sqlite` (no extra database).
> - **External contract**: Keep API paths, response shapes, and UI design unchanged.

---

## 1. Pipeline Architectures (Mermaid)

### 1.1 Ingestion Pipeline

```mermaid
flowchart LR
    DB[(SQLite DB<br/>database/ecommerce_crm.sqlite)] --> Loader[ingestion/loader.py<br/>Extract rows & schema]
    Loader --> PEP_In[policy/pep/ingestion.py<br/>Ingestion PEP]
    PEP_In <-->|Ask: doc_type, source_table,<br/>allowed roles, sensitivity| PDP[policy/pdp/<br/>roles + rag_rules]
    PEP_In -->|Log ALLOW / DENY| Audit[audit/logger.py<br/>audit_logs]
    PEP_In --> Chunker[ingestion/chunker.py<br/>chunk_text + metadata_json]
    Chunker --> Embedder[llm/embedder.py<br/>Ollama nomic-embed-text:latest]
    Embedder --> Store[vectorstore/sqlite_store.py<br/>Idempotent upsert into rag_chunks]
    Store --> DB
```

### 1.2 Query Pipeline

```mermaid
flowchart LR
    User([User / Next.js UI]) --> API[api/copilot.py<br/>/api/copilot/ask, /sql, /rag/search]
    API --> PEP_Sess[policy/pep/session.py<br/>Verify HMAC session]
    PEP_Sess -->|401 if missing/invalid| User
    PEP_Sess --> PEP_In[policy/pep/input.py<br/>Input PEP]
    PEP_In <-->|Evaluate query, doc_type,<br/>SQL template, CRM entity| PDP[policy/pdp/<br/>roles + rag_rules + sql_rules + crm_rules]
    PEP_In -->|403 DENY + log| Audit[audit/logger.py<br/>audit_logs]
    PEP_In -->|ALLOW| Intent[query/intent.py<br/>greeting / help / domain]
    Intent -->|domain| QPipe[query/pipeline.py]
    QPipe --> Embedder[llm/embedder.py<br/>768-dim query vector]
    Embedder --> PEP_Ret[policy/pep/retrieval.py<br/>Pre-ranking role filter]
    PEP_Ret --> VStore[vectorstore/sqlite_store.py<br/>Cosine ranking on allowed chunks]
    QPipe --> Ctx[query/context.py<br/>Projected SQL + masked CRM]
    Ctx <--> PEP_Ret
    VStore --> LLM[llm/chat_client.py<br/>Ollama gemma4:12b / fallback]
    Ctx --> LLM
    Intent -->|conversational| LLM
    LLM --> PEP_Out[policy/pep/output.py<br/>Output PEP: validate & redact<br/>answer, table, hits vs role]
    VStore --> PEP_Out
    Ctx --> PEP_Out
    PEP_Out <-->|Output policy check| PDP
    PEP_Out -->|Log final ALLOW / REDACT| Audit
    PEP_Out --> User
```

---

## 2. Component Responsibilities, Inputs & Outputs

| Layer / Package | Module | Responsibility | Inputs | Outputs |
| :--- | :--- | :--- | :--- | :--- |
| **API Routers** (`backend/api/`) | `auth.py`, `rbac.py`, `copilot.py`, `dashboard.py`, `deals.py`, `pipelines.py`, `leads.py`, `contacts.py`, `accounts.py`, `activities.py`, `products.py`, `quotes.py`, `attributes.py` | HTTP request parsing, status codes (`401`/`403`/`404`/`400`), calling session/input/output PEPs, delegating to services/repositories. Zero direct SQL or policy logic. | FastAPI `Request`, cookies/headers, path/query/JSON body | JSON responses preserving existing API paths and shapes |
| **App Bootstrap** | `backend/main.py` | FastAPI app creation, restricted CORS middleware (`FRONTEND_ORIGIN`), health route or router wiring only. | Environment config (`FRONTEND_ORIGIN`, `RBAC_SESSION_SECRET`, `ALLOW_DEMO_SWITCH`) | Configured `FastAPI` ASGI `app` |
| **PDP (Policy Decision Point)** (`backend/policy/pdp/`) | `roles.py` | Canonical role lattice (`intern < analyst < manager`), role metadata (without `demo_pin` in public matrix), credentials lookup, session secret validation (`>= 32` bytes). | `role`, token/credential assertions | Validated role, role profile (PIN-free), capability sets |
| **PDP** | `rag_rules.py` | Deny-by-default RAG authorization: allowed `doc_types`, `schema_relations`, `RESTRICTED_TOPIC_RULES`, output-leak patterns, and ingestion `metadata_json` access labels. | `role`, `query_text`, `requested_doc_type`, candidate output | `PolicyDecision(allowed, reason, allowed_doc_types, allowed_schema_relations)` |
| **PDP** | `sql_rules.py` | Allowlisted `SQL_TEMPLATES` authorization & column projection matrix per role (decision rules only; SQL building/execution lives outside policy). | `role`, `query_id` | `PolicyDecision(allowed, resource, projected_columns, reason)` |
| **PDP** | `crm_rules.py` | Deny-by-default CRM & catalog authorization rules per `(role, resource, action)` (read/create/update/delete/convert) and PII masking level (`email`, `phone`, `unit_cost`). | `role`, `resource` (`deals`, `leads`, `contacts`, `accounts`, `activities`, `quotes`, `pipelines`, `attributes`, `products`, `dashboard`, `search`), `action` | `PolicyDecision(allowed, reason, masking_policy)` |
| **PEP (Policy Enforcement Point)** (`backend/policy/pep/`) | `session.py` | Extracts & verifies `crm_rbac_session` HMAC cookie / Bearer token, server-side CAPTCHA store & verification, `ALLOW_DEMO_SWITCH` gate for `quick_switch`. Fails closed with `401`. | HTTP `Authorization` header / cookie, auth credentials, CAPTCHA response | Verified `SessionUser` dict or `401`/`403` enforcement error + audit record |
| **PEP** | `ingestion.py` | Gates ingestion documents/rows against PDP before chunking; attaches RBAC access metadata (`allowed_roles`, `doc_type`, `sensitivity`) to each document. | Raw DB extraction records, `role` (`manager`) | Authorized ingestion records + `metadata_json` tags (or `DENY`) |
| **PEP** | `input.py` | Enforces PDP decisions on incoming `/api/copilot/*`, `/api/rag/*`, and CRM/SQL endpoints before any embedding, SQL, or LLM call. | `SessionUser`, user question / `query_id` / CRM action | Authorized request context or `403 DENY` payload + audit event |
| **PEP** | `retrieval.py` | Enforces role pre-filtering constraints (`doc_type IN (...)`, `source_table IN (...)`) before similarity ranking, and enforces CRM/SQL column projection & masking on fetched rows. | `PolicyDecision`, query parameters | Role-scoped SQL filter clauses, projected SQL rows, role-masked CRM records |
| **PEP** | `output.py` | Post-LLM and post-query gate: scans/validates generated `answer`, `table`, and `hits` against `role` via PDP (`rag_rules` + `crm_rules`), strips/redacts disallowed fields or leaks, logs anomalies. | `role`, `answer`, `table`, `hits` | Verified/redacted `{answer, table, hits}` safe for caller role |
| **Ingestion** (`backend/ingestion/`) | `loader.py` | Extracts structured & textual source documents from `database/ecommerce_crm.sqlite` tables/views (products, inventory/ops, promotions, monthly sales, customer segments, customers, payments, schema). | SQLite connection (`db/client.py`) | Normalized source document dicts (`doc_key`, `doc_type`, `source_table`, `text`, `metadata`) |
| **Ingestion** | `chunker.py` | Deterministic text chunking (ported from v1 `rag.py` `chunk_text`, adapted for SQLite—no PostgreSQL/pgvector) with overlap & SHA-256 `content_hash`. | Authorized source documents from `ingestion` PEP | Chunk records `(doc_key, doc_type, source_table, chunk_index, content, content_hash, metadata_json)` |
| **Ingestion** | `pipeline.py` | Orchestrates `loader -> ingestion PEP -> chunker -> llm/embedder -> vectorstore/sqlite_store`, idempotent & safe to re-run (skips unchanged `content_hash`). | `force: bool`, `batch_size: int`, caller `session` | Indexing summary (`total_chunks`, `embedded_now`, `skipped_unchanged`) |
| **Query** (`backend/query/`) | `intent.py` | Deterministic conversational intent router (`greeting`, `thanks`, `farewell`, `ack`, `help`, `domain`) and conversational capability replies. | `question`, `role` | `intent` label and optional canned help reply |
| **Query** | `context.py` | Matches SQL template IDs, builds/executes allowlisted projected SQL (moved out of `pdp.py`), and fetches PDP-authorized CRM context (`leads`, `deals`). | `role`, `question`, `query_id`, `limit` | `table_data` dict, `crm_summary` string, `crm_open_deals` metrics |
| **Query** | `pipeline.py` | Orchestrates Query pipeline: `Input PEP -> intent -> (Embedder + Retrieval PEP + VectorStore) + (Context + Retrieval PEP) -> ChatClient -> Output PEP -> Audit`. | `SessionUser`, `question`, `doc_type`, `top_k`, `history` | Full `/api/copilot/ask` response dict |
| **LLM** (`backend/llm/`) | `embedder.py` | Shared embedding client for both `ingestion/` and `query/`: calls Ollama `/api/embed` (`nomic-embed-text:latest`, 768-dim) with loopback proxy bypass and L2 normalization. | `texts: list[str]` (sync or async) | L2-normalized `np.ndarray` of shape `(N, 768)` |
| **LLM** | `chat_client.py` | Shared Ollama chat client (`gemma4:12b`, `think: False`, `keep_alive: "15m"`, `timeout: 90s`) plus deterministic grounded fallback synthesizer when Ollama is offline. | `role`, `question`, `history`, `context_summary`, `conversational_only` | `(answer_text, model_used)` |
| **Vector Store** (`backend/vectorstore/`) | `sqlite_store.py` | SQLite persistence & retrieval over `rag_chunks`: idempotent chunk/vector upsert, role-filtered SQL fetch (`WHERE doc_type IN (...)`), cosine dot-product ranking (+ lexical tie-break / offline lexical fallback). | Query vector / text, `allowed_doc_types`, `allowed_schema_relations`, `top_k` | Ranked `hits` list + embedding backend name |
| **Audit** (`backend/audit/`) | `logger.py` | Append-only audit writer (`log_audit_event`, truncating `request_detail` to 1,000 chars) and manager-scoped reader (`list_recent_audit_logs`). | `role`, `action`, `resource`, `decision`, `reason`, `request_detail`, `result_count` | Inserted `audit_id` / audit log rows |
| **CRM & DB** (`backend/crm/`, `backend/db/`) | `crm/repositories.py`, `crm/masking.py`, `db/client.py`, `db/seed.py` | Single WAL-mode SQLite connection factory (`database/ecommerce_crm.sqlite`), CRM CRUD/query helpers, unified role-based PII/cost masking. | SQLite queries, role masking policy | Dict/list CRM & dashboard records |
| **Frontend** (`src/`) | Next.js App Router (`src/app/*`, `src/frontend/*`) | Preserved UI shell, dashboard, CRM views, RBAC matrix/audit view, and Copilot panel proxying `/api/*` via `next.config.ts` to FastAPI. | User interactions, session cookie | HTTP requests to `/api/*`, rendered UI |

---

## 3. Folder Trees (Current vs. Target)

### 3.1 Current Folder Tree (Verified on Disk & `git ls-files`)

```text
crm/
├── .gitignore                        # Missing __pycache__/ and *.sqlite-wal / *.sqlite-shm
├── AGENTS.md
├── README.md                         # Default create-next-app boilerplate (stale)
├── architecture.md                   # Old bipartite doc (stale claims)
├── package.json
├── package-lock.json
├── next.config.ts                    # Proxies /api/* -> http://127.0.0.1:8000/api/*
├── tsconfig.json
├── eslint.config.mjs
├── scripts/
│   └── dev.mjs                       # Spawns uvicorn backend.main:app + Next.js
├── public/
├── agents/
│   ├── README.md
│   └── workloads/                    # 6 workloads, 12 AGENT.md files (stale module/route paths)
├── database/
│   ├── README.md                     # Claims node:sqlite / database/index.ts (stale)
│   ├── diagnostics.py
│   ├── ecommerce_crm.sqlite          # Active WAL SQLite DB (24 tables, 3 views, 164 pre-seeded rag_chunks)
│   └── schema.sql
├── data/                             # Legacy/stale 4KB SQLite + WAL/SHM files tracked in git
│   ├── crm.sqlite{,-shm,-wal}
│   └── ecommerce_crm.sqlite{,-shm,-wal}
├── backend/
│   ├── __init__.py
│   ├── __pycache__/                  # Tracked in git (to be untracked)
│   ├── main.py                       # 1,210 lines: app, CORS, all 46 routes, raw SQL, missing auth
│   ├── requirements.txt              # Missing numpy
│   ├── crm/
│   │   ├── __init__.py
│   │   ├── __pycache__/              # Tracked in git
│   │   └── repositories.py           # CRM queries + email/phone masking + dashboard
│   ├── db/
│   │   ├── __init__.py
│   │   ├── __pycache__/              # Tracked in git
│   │   ├── client.py                 # Sole DB connection factory -> database/ecommerce_crm.sqlite
│   │   └── seed.py                   # Minimal fallback seed (pipelines/stages only)
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── __pycache__/              # Tracked in git
│   │   ├── engine.py                 # Intent, LLM chat, SQL matching, CRM context, no Output PEP
│   │   └── vector_store.py           # Embedding, reindex existing chunks, vector search
│   └── security/
│       ├── __init__.py
│       ├── __pycache__/              # Tracked in git
│       ├── pdp.py                    # Roles, PINs, SQL_TEMPLATES, build_projected_sql, crypto, CAPTCHA
│       └── pep.py                    # Auth verify, audit logging, SQL/RAG PEP, health, tokenizer
└── src/
    ├── app/                          # 12 Next.js App Router pages
    └── frontend/                     # CrmShell, CopilotPanel, RbacProvider, roles.ts, types.ts
```

### 3.2 Target Folder Tree (After Phases 2–4)

```text
crm/
├── .gitignore                        # Ignores __pycache__/, *.pyc, *.sqlite-wal, *.sqlite-shm
├── AGENTS.md
├── README.md                         # Updated to match refactored Python + Next.js architecture
├── architecture.md                   # This specification (updated post-implementation)
├── package.json
├── next.config.ts
├── scripts/
│   └── dev.mjs
├── agents/
│   ├── README.md                     # Updated module paths
│   └── workloads/                    # Updated file paths in AGENT.md specs
├── database/
│   ├── README.md
│   ├── diagnostics.py
│   ├── ecommerce_crm.sqlite          # Sole SQLite DB (cleanly checkpointed; WAL/SHM gitignored)
│   └── schema.sql
├── backend/
│   ├── __init__.py
│   ├── main.py                       # App setup, restricted CORS, and router registration only
│   ├── requirements.txt              # Includes numpy (+ pytest/httpx test deps if separated/listed)
│   ├── api/
│   │   ├── __init__.py
│   │   ├── auth.py                   # /api/health, /api/auth/captcha, /api/auth/verify, /api/auth/session
│   │   ├── rbac.py                   # /api/rbac/matrix, /api/rbac/audit-logs
│   │   ├── copilot.py                # /api/copilot/ask, /api/copilot/sql, /api/rag/search, /api/rag/reindex
│   │   ├── dashboard.py              # /api/dashboard, /api/search
│   │   ├── deals.py                  # /api/deals, /api/deals/{deal_id}
│   │   ├── pipelines.py              # /api/pipelines
│   │   ├── leads.py                  # /api/leads, /api/leads/{lead_id}, /api/leads/{lead_id}/convert
│   │   ├── contacts.py               # /api/contacts, /api/contacts/{contact_id}
│   │   ├── accounts.py               # /api/accounts, /api/accounts/{account_id}
│   │   ├── activities.py             # /api/activities, /api/activities/{activity_id}
│   │   ├── products.py               # /api/products
│   │   ├── quotes.py                 # /api/quotes, /api/quotes/{quote_id}
│   │   └── attributes.py             # /api/attributes
│   ├── policy/
│   │   ├── __init__.py
│   │   ├── pdp/
│   │   │   ├── __init__.py
│   │   │   ├── roles.py              # ROLES, ROLE_PROFILES (PIN-safe view), credentials, secret validation
│   │   │   ├── rag_rules.py          # RAG_DOC_TYPES_BY_ROLE, SCHEMA_RELATIONS_BY_ROLE, RESTRICTED_TOPIC_RULES, output rules
│   │   │   ├── sql_rules.py          # SQL template allowlist & role column permissions (no SQL strings/execution)
│   │   │   └── crm_rules.py          # CRM/catalog action permissions & PII/cost masking rules per role
│   │   └── pep/
│   │       ├── __init__.py
│   │       ├── session.py            # Session HMAC extraction/verification, server-side CAPTCHA store, ALLOW_DEMO_SWITCH
│   │       ├── ingestion.py          # Ingestion PEP (authorizes DB extraction & assigns access metadata_json)
│   │       ├── input.py              # Input PEP (auth + PDP checks on Copilot, SQL, and CRM endpoints)
│   │       ├── retrieval.py          # Retrieval PEP (role pre-filters for vector store, SQL projection, CRM masking)
│   │       └── output.py             # Output PEP (post-LLM/query role check & redaction on answer, table, hits)
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── loader.py                 # Extracts corpus documents from SQLite tables/views
│   │   ├── chunker.py                # Ported chunk_text + content_hash + metadata_json builder
│   │   └── pipeline.py               # Database -> Ingestion PEP -> Chunker -> Embedder -> VectorStore
│   ├── query/
│   │   ├── __init__.py
│   │   ├── pipeline.py               # User -> Input PEP -> Embed -> VectorStore -> LLM -> Output PEP -> User
│   │   ├── intent.py                 # Conversational intent detection & role-capability responses
│   │   └── context.py                # SQL template definitions/execution + CRM context retrieval
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── embedder.py               # Shared Ollama nomic-embed-text:latest client (sync & async)
│   │   └── chat_client.py            # Shared Ollama gemma4:12b client + deterministic fallback synthesizer
│   ├── vectorstore/
│   │   ├── __init__.py
│   │   └── sqlite_store.py           # rag_chunks upsert, role-filtered candidate fetch, cosine + lexical search
│   ├── audit/
│   │   ├── __init__.py
│   │   └── logger.py                 # Append-only audit_logs writer & reader
│   ├── crm/
│   │   ├── __init__.py
│   │   ├── masking.py                # Unified role-based email/phone/unit_cost masking helpers
│   │   └── repositories.py           # Existing CRM, catalog & dashboard SQLite repositories
│   ├── db/
│   │   ├── __init__.py
│   │   ├── client.py                 # Sole SQLite WAL connection factory
│   │   └── seed.py                   # Fallback pipeline/stage seed
│   └── tests/                        # Automated pytest suite covering auth, PDP/PEP, masking, ingestion & output PEP
└── src/                              # Unchanged unless an import/API fix requires an edit (e.g. demo_pin/quick_switch UX)
```

---

## 4. Complete API Route Table (46 Routes)

| Method & Path | Current Caller Access (Verified in `backend/main.py`) | Target Caller Access (Phase 2/3 PDP + PEP) | Enforcement Notes |
| :--- | :--- | :--- | :--- |
| `GET /api/health` | Public (no auth) | Public (no auth) | Returns PEP/SQLite/Ollama readiness; no secrets or PII |
| `GET /api/auth/captcha` | Public (leaks code inside signed token AND plaintext `spoken_hint`) | Public (no auth) | Store CAPTCHA answer server-side with TTL; remove `code` from token & remove `spoken_hint` leak |
| `POST /api/auth/verify` | Public; `quick_switch=true` mints `manager` without PIN/CAPTCHA | Public for PIN+CAPTCHA; `quick_switch=true` gated by `ALLOW_DEMO_SWITCH=true` (default `false`) | Require `RBAC_SESSION_SECRET` (>= 32 bytes); return `403` if `quick_switch=true` when disabled |
| `DELETE /api/auth/verify` | Public (clears session cookie) | Public | Clears `crm_rbac_session` cookie |
| `GET /api/auth/session` | Authenticated (`401` if missing/invalid) | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Verified HMAC session required |
| `GET /api/rbac/matrix` | Public (no auth; exposes `demo_pin` in `ROLE_PROFILES`) | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Strip `demo_pin` from `ROLE_PROFILES` response; requires valid session |
| `GET /api/rbac/audit-logs` | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Keep fail-closed PDP/PEP + log denied probes |
| `POST /api/copilot/ask` | Authenticated (`401` if anon; no Output PEP; unchecked CRM context) | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Input PEP -> PDP -> Retrieval/SQL/CRM -> LLM -> Output PEP -> Audit |
| `POST /api/rag/search` | Authenticated (`401` if anon; no Output PEP) | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Input PEP -> PDP -> role pre-filtered vector search -> Output PEP |
| `POST /api/rag/reindex` | `manager` only (`403` even when anonymous!) | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Fix `401` vs `403`; run Ingestion PEP -> Chunker -> Embedder -> `rag_chunks` |
| `POST /api/copilot/sql` | Authenticated (`401` if anon) | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Input PEP -> PDP `sql_rules` -> projected SQL -> Output PEP |
| `GET /api/dashboard` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; `gross_profit` nulled & CRM emails masked for `intern` |
| `GET /api/search` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; role-masked deals/leads/contacts/accounts |
| `GET /api/deals` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; `contact_email` masked by role |
| `POST /api/deals` | Anonymous treated as `intern` -> `403`; `analyst`, `manager` allowed | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Fix `401` for anon; PDP `crm_rules`; return masked deal |
| `GET /api/deals/{deal_id}` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; `contact_email` masked by role |
| `PATCH /api/deals/{deal_id}` | Anonymous treated as `intern` -> `403`; `analyst`, `manager` allowed | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Fix `401` for anon; PDP `crm_rules`; return masked deal |
| `DELETE /api/deals/{deal_id}` | `manager` only (`403` if anonymous!) | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Fix `401` for anon; PDP `crm_rules` |
| `GET /api/pipelines` | **Public (no session check)** | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Require session + PDP `crm_rules` |
| `POST /api/pipelines` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `PATCH /api/pipelines` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `GET /api/leads` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; `email`/`phone` masked by role |
| `POST /api/leads` | `analyst`, `manager` (`403` if anon; **returns unmasked lead**) | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Fix `401` for anon; PDP `crm_rules`; apply role masking on returned row |
| `PATCH /api/leads/{lead_id}` | **Public (no session check; returns unmasked lead)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules`; apply role masking on returned row |
| `DELETE /api/leads/{lead_id}` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `POST /api/leads/{lead_id}/convert` | **Public (no session check; returns deal with unmasked `contact_email`)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules`; pass `role` to `get_deal_by_id` |
| `GET /api/contacts` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; `email`/`phone` masked by role |
| `POST /api/contacts` | `manager` only (`403` if anon; returns unmasked row) | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Fix `401` for anon; PDP `crm_rules`; apply role masking helper |
| `PATCH /api/contacts/{contact_id}` | **Public (no session check; returns unmasked contact)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules`; apply role masking on returned row |
| `DELETE /api/contacts/{contact_id}` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `GET /api/accounts` | **Public (no session check)** | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Require session + PDP `crm_rules`; mask `phone` for non-manager |
| `POST /api/accounts` | **Public (no session check)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules`; mask `phone` on response |
| `DELETE /api/accounts/{account_id}` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `GET /api/activities` | **Public (no session check)** | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Require session + PDP `crm_rules` |
| `POST /api/activities` | **Public (no session check)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules` |
| `PATCH /api/activities/{activity_id}` | **Public (no session check)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules` |
| `DELETE /api/activities/{activity_id}` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `GET /api/products` | Anonymous treated as `intern` | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | PDP `crm_rules`; `unit_cost` nulled for `intern` |
| `POST /api/products` | `manager` only (`403` if anonymous!) | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Fix `401` for anon; PDP `crm_rules` |
| `GET /api/quotes` | **Public (no session check)** | `analyst`, `manager` (or all authenticated w/ masking—see note below) | Require session + PDP `crm_rules` (`intern` denied per `ROLE_PROFILES`, or read-only masked; verify against UI `/deals/[id]`) |
| `POST /api/quotes` | **Public (no session check)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules` |
| `PATCH /api/quotes/{quote_id}` | **Public (no session check)** | `analyst`, `manager` (`401` if anon, `403` if `intern`) | Require session + PDP `crm_rules` |
| `DELETE /api/quotes/{quote_id}` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `GET /api/attributes` | **Public (no session check)** | Authenticated: `intern`, `analyst`, `manager` (`401` if anon) | Require session + PDP `crm_rules` |
| `POST /api/attributes` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |
| `DELETE /api/attributes` | **Public (no session check)** | `manager` only (`401` if anon, `403` if `intern`/`analyst`) | Require session + PDP `crm_rules` |

> **Design Note for `GET /api/quotes` & `intern`**: `ROLE_PROFILES.analyst` explicitly lists `CRM Deals, Leads & Quotes (analytics)`, while `intern` only lists `CRM Deals & Leads (PII masked)`. In `GET /api/deals/{deal_id}`, `quotes` can be omitted/empty for `intern`, and `GET /api/quotes` will return `403` for `intern` unless `intern` read-only quote viewing is desired. Confirm in Phase 2 approval.

---

## 5. File Move & Migration Table (`git mv`)

| Old Path | New Path | Action / Reason |
| :--- | :--- | :--- |
| `backend/security/pdp.py` | `backend/policy/pdp/roles.py` (+ split to `rag_rules.py`, `sql_rules.py`, `crm_rules.py`, `query/context.py`, `policy/pep/session.py`) | `git mv` primary file to `backend/policy/pdp/roles.py`; extract RAG/SQL/CRM rules into `policy/pdp/*`, move SQL templates/builder out of policy into `query/context.py`, and move session/CAPTCHA enforcement into `policy/pep/session.py`. |
| `backend/security/pep.py` | `backend/policy/pep/input.py` (+ split to `session.py`, `retrieval.py`, `audit/logger.py`, `api/auth.py`) | `git mv` to `backend/policy/pep/input.py`; separate session/CAPTCHA, audit logging, retrieval projection/masking, and health check out of monolithic `pep.py`. |
| `backend/rag/engine.py` | `backend/query/pipeline.py` (+ split to `intent.py`, `context.py`, `llm/chat_client.py`) | `git mv` to `backend/query/pipeline.py`; separate intent detection, SQL/CRM context loading, and Ollama chat client (`llm/chat_client.py` shared with ingestion/query). |
| `backend/rag/vector_store.py` | `backend/vectorstore/sqlite_store.py` (+ split `llm/embedder.py`, `ingestion/pipeline.py`) | `git mv` to `backend/vectorstore/sqlite_store.py`; extract shared Ollama embedding client to `backend/llm/embedder.py` and indexing orchestration to `backend/ingestion/pipeline.py`. |
| `backend/main.py` | `backend/main.py` (+ split routes into `backend/api/*.py`) | Keep `backend/main.py` as thin app + CORS + router registration; move all 46 route handlers into 13 domain routers under `backend/api/`. |
| `backend/crm/repositories.py` | `backend/crm/repositories.py` (+ extract `backend/crm/masking.py`) | Keep repositories in `backend/crm/`; extract unified email/phone/unit_cost masking helpers into `backend/crm/masking.py` used by both CRM routes and `policy/pep/output.py`. |
| `backend/db/client.py`, `backend/db/seed.py` | `backend/db/client.py`, `backend/db/seed.py` | Retained in place as sole SQLite WAL connection factory & fallback seed. |
| *(new)* | `backend/policy/pep/ingestion.py`, `backend/policy/pep/output.py` | New Ingestion PEP and Output PEP enforcing PDP decisions at ingestion and before returning LLM/SQL/RAG responses. |
| *(new)* | `backend/ingestion/loader.py`, `backend/ingestion/chunker.py`, `backend/ingestion/pipeline.py` | Port document extraction, `chunk_text`, and idempotent SQLite `rag_chunks` indexing from Version 1 (`rag.py`) without PostgreSQL/pgvector. |
| *(new)* | `backend/tests/test_*.py` | Automated test suite for all 8 security fixes, PDP/PEP invariants, ingestion chunking, and output filtering. |
| `backend/**/__pycache__/*.pyc` | *(untracked via `git rm --cached` + `.gitignore`)* | Remove compiled Python bytecode from git tracking. |
| `data/crm.sqlite*`, `data/ecommerce_crm.sqlite*` | *(checkpoint & `git rm --cached` WAL/SHM; clarify/clean legacy `data/`)* | Stop app, checkpoint SQLite WALs so no data is lost, untrack `*.sqlite-wal` / `*.sqlite-shm`, and add patterns to `.gitignore`. |

---

## 6. Gap Analysis (Old Docs & Prompt Findings vs. Actual Code)

### 6.1 Claims in Old `architecture.md` That the Code Does Not Meet

| Old `architecture.md` Claim | Actual Code Reality |
| :--- | :--- |
| **§3.1 (`backend/security/pdp.py`, `pep.py`)**: *"Request -> getSessionFromRequest -> Invalid/Missing -> 401 Unauthorized (fail-closed)"* | **23 routes had zero session check** (`GET /api/rbac/matrix`, `GET/POST/PATCH /api/pipelines`, `PATCH/DELETE /api/leads/{id}`, `POST /api/leads/{id}/convert`, `PATCH/DELETE /api/contacts/{id}`, `GET/POST/DELETE /api/accounts*`, `GET/POST/PATCH/DELETE /api/activities*`, `GET/POST/PATCH/DELETE /api/quotes*`, `GET/POST/DELETE /api/attributes`). **7 read routes treated anonymous users as `"intern"`** (`dashboard`, `search`, `deals`, `deals/{id}`, `leads`, `contacts`, `products`). **7 write/admin routes returned `403` instead of `401` when anonymous**. (`getSessionFromRequest` is also an old TS name; Python uses `_get_session`.) |
| **§7 (`B1-AUTH`)**: *"Require `RBAC_SESSION_SECRET` (`>= 32` bytes env-injected in production), distorted SVG CAPTCHA challenge-response, constant-time verification, and strict disablement of `quick_switch` outside local dev."* | `RBAC_SESSION_SECRET` falls back to hardcoded `"local-onprem-rbac-gateway-dev-secret-2026"` (`pdp.py:619`). `quick_switch=true` has **no env guard** and grants a `manager` session without PIN or CAPTCHA (`pep.py:103`). CAPTCHA answer `"code"` is readable inside the base64url-encoded `captcha_token` AND leaked in plaintext `"spoken_hint"` (`pdp.py:667,693`). |
| **§7 (`B1-RBAC`)**: *"Wrap every new CRM/ERP API route in PEP authorization before touching `getDb()`."* | No CRM PDP rules existed. 23 routes hit `get_connection()` directly in `backend/main.py` without PDP or PEP checks. `GET /api/rbac/matrix` exposed `ROLE_PROFILES` (including `demo_pin`) without login. |
| **§3.1 & §7 (`B1-PII`)**: *"Repository Masking Heuristic (`maskEmail`, `maskPhone`)"* | `POST /api/leads`, `PATCH /api/leads/{id}`, `POST /api/contacts`, and `PATCH /api/contacts/{id}` return unmasked SQLite rows directly. `POST /api/leads/{id}/convert` calls `get_deal_by_id(deal_id)` defaulting to `role="manager"`, leaking unmasked `contact_email`. `engine.py` uses a different `_mask_email_value` (`ab***@domain`) for `intern` than `repositories.py` (`restricted@masked`). |
| **§3.2**: *"Sends only RBAC-filtered vector hits, projected SQL rows... never invent or leak restricted fields outside the caller's role."* | **No Output PEP**: `llm_answer`, `table_data`, and `hits` go straight to the caller without role validation/redaction. `query_crm_context_for_question()` and the `crm_open_deals` query in `engine.py:512-519` execute without consulting any CRM PDP rule. |
| **§2 & §3.2**: *"rag_chunks (`164` chunks across `8` `doc_type` scopes)"* | No ingestion/chunking pipeline exists in code; `164` chunks sit pre-populated in `database/ecommerce_crm.sqlite`. `vector_store.py:index_rag_chunks()` only re-embeds existing `rag_chunks` rows. |
| **§1 & §2 (`src/types/node-sqlite.d.ts`, `database/index.ts`, `getDb()`)** | Neither `src/types/node-sqlite.d.ts` nor `database/index.ts` exists; runtime is Python `sqlite3` in `backend/db/client.py` (`get_connection()`). |
| **§3.3 (Deal Rotting Heuristic)**: *"`>= p.rotting_days`"* | `backend/rag/engine.py:267` uses `>=`, while `backend/crm/repositories.py:325` uses `>` (off-by-one discrepancy). |
| **§4 (Route Inventory)** | Misses `/api/health`, `/api/rag/search`, `/api/rag/reindex`, `DELETE /api/auth/verify`, `POST /api/products`, and lists non-existent `/api/accounts/[id]` GET (only `DELETE` exists). |
| **§2 (Sole Database Topology)** | Repo also tracks stale `data/crm.sqlite*` and `data/ecommerce_crm.sqlite*` (including `-wal`/`-shm`) and `backend/**/__pycache__/*.pyc`. |

### 6.2 Verification of Findings in `antigravity-prompt.md`

Every finding listed in `antigravity-prompt.md` was verified against the code and **all are confirmed accurate**, with additional findings noted below:

1. **Unauthenticated CRM/admin routes**: Confirmed — 23 endpoints lacked session checks entirely; 7 more write/admin routes returned `403` instead of `401` when unauthenticated.
2. **Anonymous -> `"intern"` fallback on read routes**: Confirmed in `backend/main.py` for `/api/dashboard`, `/api/search`, `/api/deals`, `/api/deals/{deal_id}`, `/api/leads`, `/api/contacts`, `/api/products`.
3. **`quick_switch=true` bypass**: Confirmed in `backend/main.py:82` and `backend/security/pep.py:97-143`. *(Additional UI impact: `RbacProvider.tsx` and `src/app/rbac/page.tsx` currently invoke `quick_switch: true`; when `ALLOW_DEMO_SWITCH` defaults to `false`, the backend will reject quick-switch and the UI sign-in modal remains usable via PIN + CAPTCHA.)*
4. **Hardcoded `RBAC_SESSION_SECRET` fallback**: Confirmed at `backend/security/pdp.py:619`.
5. **`GET /api/rbac/matrix` exposes `demo_pin` without login**: Confirmed at `backend/main.py:116-118` and `backend/security/pdp.py:44,71,90,841`. *(Additional finding: `src/frontend/roles.ts:44,68,85` also hardcodes `demo_pin` in the client bundle; `crm_rbac_session` cookie is set with `httponly=False` at `backend/main.py:91`.)*
6. **CAPTCHA answer readable in signed token**: Confirmed at `backend/security/pdp.py:667` (`sign_payload({"kind": "captcha", "code": code, "exp": exp})`). *(Additional finding: `pdp.py:693` also leaks the answer in plaintext via `"spoken_hint": " ".join(code)` in the JSON response!)*
7. **Lead/contact write routes return unmasked rows**: Confirmed at `backend/main.py:593,637,813,853`, plus `POST /api/leads/{lead_id}/convert` at line `774` calling `get_deal_by_id(deal_id)` with default `role="manager"`.
8. **CORS `allow_origins=["*"]` with `allow_credentials=True`**: Confirmed at `backend/main.py:45-51`.
9. **Non-policy code inside `pdp.py`/`pep.py`**, **missing ingestion/chunking pipeline**, **missing Output PEP**, **role pre-filtering preserved in `vector_store.py:122-148`**, **missing `numpy` in `backend/requirements.txt`**, and **tracked `__pycache__` / `*-wal` / `*-shm` files**: All confirmed.

---

## 7. Approved Next Phases (Not Started — Waiting for Approval)

- **Phase 2 (Security Fixes + Tests)**: Add `pytest` suite (`backend/tests/`) first; enforce `401` on all protected routes and PDP authorization on every CRM/catalog/RAG/SQL route; enforce `RBAC_SESSION_SECRET` (>= 32 bytes), server-side CAPTCHA store (remove `code` from token and `spoken_hint` leak), `ALLOW_DEMO_SWITCH=true` gate (default `false`), PIN-free `/api/rbac/matrix` (authenticated), role masking on all lead/contact/deal write responses, and restricted CORS origin.
- **Phase 3 (Restructure)**: Split `backend/main.py`, `backend/security/`, and `backend/rag/` via `git mv` into `api/`, `policy/pdp/`, `policy/pep/`, `ingestion/`, `query/`, `llm/`, `vectorstore/`, `audit/`, `crm/`, `db/`, `tests/`.
- **Phase 4 (Fill Gaps & Housekeeping)**: Port v1 `rag.py` extraction/chunking (`Database -> Ingestion PEP -> Chunker -> Embedder -> rag_chunks` on SQLite with `metadata_json`), add `Output PEP` (`policy/pep/output.py`), add `numpy` to `backend/requirements.txt`, checkpoint SQLite WAL & untrack `__pycache__` / `*.sqlite-wal` / `*.sqlite-shm`, update `README.md`, `architecture.md`, and `agents/`, and run full verification (`pytest`, `npm run lint`, `npm run build`, and live login + Copilot check for `intern`, `analyst`, and `manager`).
