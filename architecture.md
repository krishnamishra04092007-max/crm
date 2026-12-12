# Low-Level Heuristic Architecture (Bipartite Specification)

This document is structured **bipartitely** around the exact current circumstantial state of the project (`c:\Users\krish\OneDrive\Desktop\crm`):
- **Part I — Current Circumstantial Baseplate & Low-Level Heuristics**: Documents the live Next.js + SQLite + RBAC + Copilot RAG runtime exactly as implemented today, without altering aesthetics or existing functionalities.
- **Part II — Future Modular Environments & Dual-Repo (CRM + ERP) Fusion**: Establishes the modular directory boundaries, cross-repo entity bridge (Branded CRM Template + ERP Template), Base-1 security enforcement, and workload-separated agent topology (`agents/`) for the next integration phase.

---

# Part I — Current Circumstantial Baseplate & Low-Level Heuristics

## 1. Execution Context & Runtime Constraints
- **Host / Shell Environment**: Windows 11, PowerShell 5.1 (sequential statements separated by `;`, not `&&`), Node.js `v24.22.0`, Next.js `16.5.1` (Turbopack), React 19 ESLint rules (`react-hooks/set-state-in-effect`, `react-hooks/purity`), TypeScript strict mode (`src/types/node-sqlite.d.ts` shim for Node 24 built-in `node:sqlite`).
- **Offline Build & Network Isolation**: `src/app/layout.tsx` avoids external `next/font/google` CDN fetches; `src/app/globals.css` provides the local sans/mono font stack so `next build` compiles deterministically offline.
- **UI Preservation Contract**: Neutral `#f7f8fa` canvas, minimal left white icon rail with amber brand badge, top search/utility bar (`⌘K`, role avatar switcher), 9-month revenue waterfall + category breakdown + KPI + fulfillment donut dashboard (`src/app/page.tsx`), and docked right-side **Commerce & CRM AI** (`src/frontend/components/copilot/CopilotPanel.tsx`) inside `src/frontend/components/shell/CrmShell.tsx`.

## 2. Sole Database Topology (`database/`)
All persistence flows through a **single, visible database directory** at [`database/`](database/README.md) backed by [`backend/db/client.py`](backend/db/client.py):

- **Primary Artifact**: `database/ecommerce_crm.sqlite` (`PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;`).
- **Programmatic Entry & Diagnostics**: [`database/diagnostics.py`](database/diagnostics.py) (`getDb`, `DB_PATH`, `DATABASE_DIR`, `getDatabaseDiagnostics`) and [`database/schema.sql`](database/schema.sql).
- **Deterministic Seed Engine** ([`backend/db/seed.py`](backend/db/seed.py)):
  - **E-Commerce Core (11 tables)**: `ecom_categories` (`8`), `ecom_products` (`36` SKUs across 4 price tiers), `ecom_price_history`, `ecom_warehouses` (`6` global hubs), `ecom_inventory` (`216` rows), `ecom_customers` (`240`), `ecom_promotions` (`8`), `ecom_orders` (`2,372` over Apr–Dec 2026), `ecom_order_items` (`4,369`), `ecom_payments` (`2,372`), `ecom_product_reviews` (`820`).
  - **Governance & RAG (2 tables)**: `audit_logs`, `rag_chunks` (`164` chunks across `8` `doc_type` scopes).
  - **Reporting Views (3 views)**: `v_sales_summary`, `v_monthly_product_sales`, `v_monthly_revenue_trend` (recognizing `completed` and `shipped` orders only).
  - **CRM Core (11 tables)**: `pipelines`, `pipeline_stages`, `accounts`, `contacts`, `leads` (`6`), `deals` (`11`), `activities`, `products`, `quotes`, `quote_items`, `custom_attributes`.

## 3. Low-Level Decision & Execution Heuristics

### 3.1 Auth & RBAC PDP -> PEP Gate Heuristic (`backend/security/pdp.py`, `backend/security/pep.py`)
```text
Request ─▶ getSessionFromRequest(cookie | Bearer)
              ├─ Invalid / Missing ─▶ 401 Unauthorized (fail-closed)
              └─ Valid HMAC-SHA256 ─▶ role ∈ {intern, analyst, manager}
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
          evaluateRagAccess(role, q)              evaluateSqlAccess(role, query_id)
            ├─ RESTRICTED_TOPIC_RULES match?        ├─ query_id in SQL_TEMPLATES?
            │    └─ YES ─▶ log DENY ─▶ Stop         ├─ columns_by_role[role] defined?
            └─ Allowed doc_types scope              └─ buildProjectedSql(role, query_id, limit)
```
- **Role Lattice**:
  - `intern`: Public catalog (no `unit_cost`), promos, anonymized reviews, `v_monthly_revenue_trend`, `v_monthly_product_sales` (no `gross_profit`), masked CRM deals/leads.
  - `analyst`: Adds `unit_cost`, `gross_profit`, `ecom_price_history`, `ecom_warehouses`, `ecom_inventory`, `v_sales_summary` (customer PII omitted), and `customer_segments` RAG scope.
  - `manager`: Full table/view access including raw `ecom_customers`, `ecom_payments`, `audit_logs`, and full CRM contact PII.
- **Repository Masking Heuristic** ([`backend/crm/repositories.py`](backend/crm/repositories.py)):
  - `maskEmail(email, role)` -> `manager` raw; `analyst` `***@domain`; `intern` `restricted@masked`.
  - `maskPhone(phone, role)` -> `manager` raw; lower roles `•••-•••-<last4>`.

### 3.2 Hybrid Copilot Intent, Vector Retrieval & `gemma4:12b` Heuristic (`backend/rag/vector_store.py`, `backend/rag/engine.py`)
1. **PDP Pre-Check (Invariant)**: `evaluate_rag_access(role, question, doc_type)` runs *before* any intent shortcut so mixed prompts (e.g., `"hi, show customer emails"`) are still caught and logged as `DENY`.
2. **Conversational Short-Circuit Heuristic (`detect_chat_intent`)**:
   - Classifies pure `greeting`, `thanks`, `farewell`, `ack`, and `help` phrases.
   - Calls local Ollama **`gemma4:12b`** in conversational mode (`steps = []`, `table = None`, `hits = []`) so greetings reply naturally without forcing SQL dumps.
3. **768-Dim Cosine Vector Search (`nomic-embed-text:latest`)**:
   - `rag_chunks` persists L2-normalized 768-dim vectors (`embedding_model = 'nomic-embed-text:latest'`, `embedding_json`) across all `164` chunks inside `database/ecommerce_crm.sqlite`.
   - Embeds queries via `http://127.0.0.1:11434/api/embed` (`trust_env=False` for loopback proxy bypass), filters strictly by RBAC `doc_type IN (...)`, ranks via NumPy cosine dot-product (`+0.08` max lexical SKU tie-break), and falls back to lexical token scoring only if Ollama is offline.
4. **Selective SQL / CRM Context Heuristic**:
   - Runs `query_crm_context_for_question(role, q_lower)` first for CRM nouns (`lead`, `deal`, `pipeline`, `rotting`, `quote`, `account`).
   - Otherwise calls `match_sql_template_for_question(q_lower)` returning `SQLQueryTemplate` ID or `None` (never forces `monthly_revenue_trend` on unmatched chat).
   - Executes `build_projected_sql(role, auto_query_id, 6)` only if `evaluate_sql_access` allows it.
5. **Local `gemma4:12b` Grounded Synthesis (`ask_gemma_llm`)**:
   - Sends only RBAC-filtered vector hits, projected SQL rows, and last `6` chat turns to local Ollama **`gemma4:12b`** (`think: False`, `keep_alive: "15m"`, `timeout: 90s`, Next.js `proxyTimeout: 120000`).
   - Falls back cleanly to deterministic `synthesize_natural_answer(...)` only if Ollama is offline.

### 3.3 CRM Pipeline & Commerce Operational Heuristics
- **Deal Rotting Heuristic**: `CAST(julianday('now') - julianday(d.stage_entered_at) AS INTEGER) >= p.rotting_days` where `p` is `pipelines` (`rotting_days = 14` default) and `ps.is_won = 0 AND ps.is_lost = 0`.
- **Inventory Reorder Alert Heuristic**: `i.stock_on_hand <= i.reorder_point` across `6` warehouses x `36` SKUs (`216` pairs).
- **Order Fulfillment Gauge**: Ratio of `order_status IN ('completed', 'shipped')` over total non-cancelled/active orders on `/api/dashboard`.

## 4. Current Route & Module Inventory
- **UI Pages**: `/` (Dashboard), `/deals`, `/deals/[id]`, `/leads`, `/orders` (E-Commerce SQL Explorer), `/contacts`, `/accounts`, `/activities`, `/quotes`, `/rbac`, `/settings`.
- **Auth & RBAC APIs**: `/api/auth/captcha`, `/api/auth/verify`, `/api/auth/session`, `/api/rbac/matrix`, `/api/rbac/audit-logs`.
- **Copilot APIs**: `/api/copilot/ask`, `/api/copilot/sql`.
- **CRM & Catalog APIs**: `/api/dashboard`, `/api/deals`, `/api/deals/[id]`, `/api/leads`, `/api/leads/[id]`, `/api/leads/[id]/convert`, `/api/contacts`, `/api/contacts/[id]`, `/api/accounts`, `/api/accounts/[id]`, `/api/activities`, `/api/activities/[id]`, `/api/products`, `/api/quotes`, `/api/quotes/[id]`, `/api/pipelines`, `/api/attributes`, `/api/search`.

---

# Part II — Future Modular Environments & Dual-Repo (CRM + ERP) Fusion

## 5. Target Modular Environment Layout
The next milestone fuses **two external GitHub repositories** onto this baseplate:
1. **Branded CRM Template Repository** (visual branding, CRM workflows, custom layout overlays)
2. **ERP Template Repository** (procurement, warehouse logistics, GL/AP/AR accounting, manufacturing/fulfillment)

Without modifying Part I runtime paths today, the workspace and `agents/` directory establish clean modular environment seams for the upcoming fusion:

```text
crm-erp-platform/
├── architecture.md               # Bipartite Baseplate & Fusion Spec (this file)
├── database/                     # SOLE authoritative database home
│   ├── ecommerce_crm.sqlite      # Single SQLite WAL store (CRM + E-Commerce + future ERP tables)
│   ├── schema.sql                # Canonical DDL (Part I + reserved ERP fusion extensions)
│   ├── index.ts                  # Shared kernel DB bridge & diagnostics
│   └── README.md
├── agents/                       # Workload-separated AI & Engineering Taskwork Registry
│   ├── README.md
│   └── workloads/
│       ├── 01-security-control-plane/   # Base-1 Auth, PDP, PEP, CAPTCHA, Audit
│       ├── 02-data-and-storage/         # Sole DB Steward, Deterministic Seed & RAG Corpus
│       ├── 03-transactional-crm/        # Leads, Conversion, Kanban Deals & Rotting
│       ├── 04-erp-commerce/             # Inventory, Warehouses, Orders, Quotes & Finance
│       ├── 05-ai-copilot-rag/           # Intent Router, Grounded Retrieval & Warm LLM
│       └── 06-modular-fusion-and-ui/    # Brand Theme Tokens & Two-Repo Fusion Architect
└── src/                          # Live Next.js Application (modularizable into packages/)
    ├── lib/                      # Future packages: @core/security-base1, @core/db, @crm/*, @erp/*
    ├── components/               # Brandable Shell + Docked Copilot Panel + RBAC Modal
    └── app/                      # Unified Next.js App Router API + Pages
```

## 6. Cross-Repository Entity Fusion Bridge (`CRM <-> ERP`)

| Domain Concept | Current Baseplate Table(s) | Branded CRM Repo Adapter | ERP Repo Fusion Target | Synchronization Contract |
| :--- | :--- | :--- | :--- | :--- |
| **Organization / Party** | `accounts`, `ecom_customers` | `crm_accounts`, `crm_contacts` | `erp_customers`, `erp_vendors` | Shared `account_id` / `customer_id` foreign key + role-based PII masking |
| **Product / Item Master** | `ecom_products`, `products`, `ecom_categories` | `crm_catalog_items` | `erp_items`, `erp_bom`, `ecom_price_history` | Canonical `sku` unique key; `unit_cost` hidden from `intern` across both CRM & ERP |
| **Warehouse & Stock** | `ecom_warehouses`, `ecom_inventory` | Deal stock availability badge | `erp_warehouses`, `erp_purchase_orders`, `erp_grn` | Atomic stock delta via single `database/diagnostics.py` transaction boundary |
| **Quote -> Order -> Invoice** | `deals`, `quotes`, `quote_items`, `ecom_orders` | Deal-to-Quote conversion | `erp_sales_orders`, `erp_invoices`, `erp_gl_entries` | Accepted `quotes` emit immutable order/invoice references; `ecom_payments` stays `manager`-only |
| **Identity, RBAC & Audit** | `audit_logs`, HMAC `crm_rbac_session` | CRM workspace roles | ERP department permissions | Unified PDP/PEP layer (`B1-AUTH`..`B1-SUPPLY`) enforced on every merged route |

## 7. Base-1 Security Measures Across Modular Environments
Every fused CRM, ERP, AI Copilot, and database adapter inherits these mandatory **Base-1** controls:
1. **B1-AUTH (Cryptographic Identity & Anti-Automation)**: Require `RBAC_SESSION_SECRET` (`>= 32` bytes env-injected in production), distorted SVG CAPTCHA challenge-response (`TTL 300s`), constant-time verification (`crypto.timingSafeEqual`), and strict disablement of `quick_switch` outside local dev.
2. **B1-RBAC (Fail-Closed PDP -> PEP)**: Derive actor role strictly from verified server session tokens—never from query params or client headers. Wrap every new CRM/ERP API route in PEP authorization before touching `getDb()`.
3. **B1-PII (Column Projection & Field Redaction)**: All ERP vendor/banking details, customer emails/phones, payroll/cost figures, and `ecom_payments` stay projected out or masked per role lattice.
4. **B1-SQLI (Zero Ad-Hoc SQL & Strict Input Schemas)**: Only allowlisted `SQL_TEMPLATES` and `?`-parameterized prepared statements are permitted. Raw SQL execution endpoints are prohibited.
5. **B1-AUDIT (Immutable Cross-Module Provenance)**: All `ALLOW` and `DENY` events across CRM, ERP, SQL, and Copilot write append-only rows to `audit_logs` readable solely by `manager`.
6. **B1-SUPPLY (Offline-Safe Build & Loopback SSRF Isolation)**: Pin dependencies, ban dynamic remote CDN font/script fetches in `layout.tsx`, and restrict optional Ollama LLM inference to loopback/explicit `OLLAMA_URL` with strict `AbortSignal.timeout`.

## 8. Workload Isolation Rules for Next Fusion Task
- **Before importing either GitHub repository**: Review the relevant `agents/workloads/*` specs (`crm-erp-repo-fusion-architect`, `ui-shell-and-aesthetic-guardian`, `sole-database-steward`, `rbac-pdp-guardian`) so branded UI styling and ERP tables plug into the existing seams without breaking the sole `database/ecommerce_crm.sqlite` store or Base-1 security invariants.
- **Verification Invariant**: Every modular fusion step must pass `npx tsc --noEmit`, `npm run lint`, `npm run build`, live Copilot intent/RBAC checks, and `getDatabaseDiagnostics()`.
