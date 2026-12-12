# Agents Directory — Workload-Separated Taskworks & Flaw Registry

This directory defines operational, governance, AI, and integration domains for the **CommerceCRM × Copilot-RAG** platform (Next.js frontend + Python FastAPI backend + sole SQLite WAL database).

## Directory Design Principles

1. **Separated by Workload**: Workloads are grouped into 6 distinct areas (security control plane, storage, transactional CRM, e-commerce/finance, Copilot RAG, and UI/fusion) aligned cleanly with `backend/` and `src/` package boundaries.
2. **Dedicated Taskworks**: Each `AGENT.md` under `agents/workloads/<workload>/<agent-name>/AGENT.md` maps to current modules, endpoints, and failure modes.
3. **Documented Project Flaws ("By-Flaws")**: Captures real bugs encountered during build and refactoring (Windows PowerShell, SQLite WAL hazards, proxy interception, fail-closed auth gaps, and known limits).
4. **Base-1 Security Baseline**: Enforces `B1-AUTH`, `B1-RBAC`, `B1-PII`, `B1-SQLI`, `B1-AUDIT`, `B1-SUPPLY`.

---

## Workload & Agent Topology

| Workload ID | Workload Profile | Primary Modules | Dedicated Agents |
| :--- | :--- | :--- | :--- |
| `01-security-control-plane` | Fail-closed auth, PDP & PEPs | `backend/policy/pdp/*`, `backend/policy/pep/*`, `backend/api/auth.py`, `backend/api/rbac.py`, `backend/audit/logger.py` | [rbac-pdp-guardian](workloads/01-security-control-plane/rbac-pdp-guardian/AGENT.md), [auth-captcha-pep-enforcer](workloads/01-security-control-plane/auth-captcha-pep-enforcer/AGENT.md) |
| `02-data-and-storage` | Single-writer WAL & ingestion corpus | `database/*`, `backend/db/client.py`, `backend/db/seed.py`, `backend/ingestion/*` | [sole-database-steward](workloads/02-data-and-storage/sole-database-steward/AGENT.md), [ecommerce-dataset-curator](workloads/02-data-and-storage/ecommerce-dataset-curator/AGENT.md) |
| `03-transactional-crm` | Interactive OLTP CRM mutations | `backend/crm/repositories.py`, `backend/api/leads.py`, `backend/api/deals.py`, `backend/api/contacts.py`, `backend/api/accounts.py`, `backend/api/activities.py` | [leads-and-conversion-agent](workloads/03-transactional-crm/leads-and-conversion-agent/AGENT.md), [pipeline-and-deals-agent](workloads/03-transactional-crm/pipeline-and-deals-agent/AGENT.md) |
| `04-erp-commerce` | Inventory, orders, catalog & quotes | `backend/api/products.py`, `backend/api/quotes.py`, `backend/api/dashboard.py`, `ecom_*`, `v_sales_summary` | [inventory-and-warehouse-agent](workloads/04-erp-commerce/inventory-and-warehouse-agent/AGENT.md), [orders-quotes-and-finance-agent](workloads/04-erp-commerce/orders-quotes-and-finance-agent/AGENT.md) |
| `05-ai-copilot-rag` | Hybrid intent, vector search, LLM & Output PEP | `backend/query/*`, `backend/vectorstore/sqlite_store.py`, `backend/llm/*`, `backend/api/copilot.py` | [copilot-intent-router-agent](workloads/05-ai-copilot-rag/copilot-intent-router-agent/AGENT.md), [local-llm-grounding-agent](workloads/05-ai-copilot-rag/local-llm-grounding-agent/AGENT.md) |
| `06-modular-fusion-and-ui` | Design preservation, theme & architecture | `src/frontend/*`, `src/app/*`, `architecture.md`, `package.json` | [ui-shell-and-aesthetic-guardian](workloads/06-modular-fusion-and-ui/ui-shell-and-aesthetic-guardian/AGENT.md), [crm-erp-repo-fusion-architect](workloads/06-modular-fusion-and-ui/crm-erp-repo-fusion-architect/AGENT.md) |

---

## Base-1 Security Baseline

| Control ID | Security Measure | Implemented Enforcement | Known Limits |
| :--- | :--- | :--- | :--- |
| **B1-AUTH** | Cryptographic session verification + bot gate | HMAC-SHA256 `crm_rbac_session` `HttpOnly` cookie/Bearer (`backend/policy/pep/session.py`), server-side CAPTCHA store (`TTL = 300s`), required `.env` `RBAC_SESSION_SECRET` (`>= 32` bytes), `ALLOW_DEMO_SWITCH` gate. | Requires `.env` configured locally; `RBAC_SESSION_SECRET` missing or short aborts startup. |
| **B1-RBAC** | Fail-closed PDP/PEP role enforcement | 42 protected API routes require session verification (`401` anon); PDP (`backend/policy/pdp/`) enforces `intern < analyst < manager` across CRM (`GET /api/quotes` denied `403` for `intern`), SQL, ingestion, and RAG. | Customer & payment tables are isolated at ingestion from `intern` doc types; CRM tables are queried live, not ingested. |
| **B1-PII** | Column projection & field masking | PDP `sql_rules.py` controls SQL projection; `repositories.py` masks emails/phones/activity PII and `unit_cost` by role; `query/context.py` masks CRM context before LLM calls; Output PEP validates outputs. | Output PEP (`output.py`) uses pattern/column/hit checks rather than a semantic classifier. |
| **B1-SQLI** | Zero raw SQL execution + parameter binding | Only allowlisted `SQL_ACCESS_RULES` execute via `build_projected_sql`; CRUD routes bind SQLite `?` parameters. | Arbitrary ad-hoc SQL is rejected by design. |
| **B1-AUDIT** | Immutable access & denial logging | Append-only `audit_logs` via `backend/audit/logger.py` (`request_detail` truncated to 1,000 chars); `GET /api/rbac/audit-logs` restricted to `manager`. | `--dry-run` ingestion intentionally skips audit writes so zero DB mutations occur. |
| **B1-SUPPLY** | Offline/network boundary & SSRF guard | Local system font stack; Ollama client (`backend/llm/`) disables proxy env (`trust_env=False`) for loopback URLs. | Requires local Ollama models (`nomic-embed-text:latest`, `gemma4:12b`) for live embeddings/LLM synthesis; lexical/deterministic fallback applies offline. |
