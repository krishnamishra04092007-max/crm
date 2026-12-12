# Agents Directory — Workload-Separated Taskworks & Flaw Registry

This directory defines every operational, governance, AI, and integration agent for the **CRM + E-Commerce + RBAC + Copilot RAG** platform, structured for upcoming **two-repository fusion (Branded CRM Template + ERP Template)** across modular runtime environments.

## Directory Design Principles

1. **Separated by Workload**: Agents are grouped into 6 distinct workload classes so latency-sensitive control-plane checks, single-writer SQLite I/O, OLTP CRM mutations, ERP analytics, hybrid RAG/LLM inference, and repository fusion builds never compete or couple.
2. **Separated by Dedicated Taskworks**: Every agent owns bounded files, schemas, endpoints, and failure modes inside its own directory (`agents/workloads/<workload>/<agent-name>/AGENT.md`).
3. **Documented Project Flaws ("By-Flaws")**: Every `AGENT.md` captures real defects, platform hazards, and edge-case bugs observed during development of this project so future repository fusion never reintroduces them.
4. **Base-1 Security Measures**: Every workload enforces baseline zero-trust controls (`B1-AUTH`, `B1-RBAC`, `B1-PII`, `B1-SQLI`, `B1-AUDIT`, `B1-SUPPLY`).

---

## Workload & Agent Topology

| Workload ID | Workload Profile | Latency / Concurrency Target | Dedicated Agents | Primary Modules |
| :--- | :--- | :--- | :--- | :--- |
| `01-security-control-plane` | Fail-closed auth, PDP & PEP | `< 10ms`, stateless HMAC + append-only audit | [rbac-pdp-guardian](workloads/01-security-control-plane/rbac-pdp-guardian/AGENT.md), [auth-captcha-pep-enforcer](workloads/01-security-control-plane/auth-captcha-pep-enforcer/AGENT.md) | `backend/security/pdp.py`, `backend/security/pep.py`, `backend/main.py (/api/)auth/*`, `backend/main.py (/api/)rbac/*` |
| `02-data-and-storage` | Single-writer WAL & deterministic seeding | Serialized writes, WAL reads | [sole-database-steward](workloads/02-data-and-storage/sole-database-steward/AGENT.md), [ecommerce-dataset-curator](workloads/02-data-and-storage/ecommerce-dataset-curator/AGENT.md) | `database/*`, `backend/db/client.py`, `backend/db/seed.py` |
| `03-transactional-crm` | Interactive OLTP CRM mutations | `< 50ms`, strict stage/PII checks | [leads-and-conversion-agent](workloads/03-transactional-crm/leads-and-conversion-agent/AGENT.md), [pipeline-and-deals-agent](workloads/03-transactional-crm/pipeline-and-deals-agent/AGENT.md) | `backend/crm/repositories.py`, `backend/main.py (/api/)leads/*`, `backend/main.py (/api/)deals/*`, CRM pages |
| `04-erp-commerce` | Multi-warehouse stock, orders & quotes | Read-heavy analytics & B2B math | [inventory-and-warehouse-agent](workloads/04-erp-commerce/inventory-and-warehouse-agent/AGENT.md), [orders-quotes-and-finance-agent](workloads/04-erp-commerce/orders-quotes-and-finance-agent/AGENT.md) | `ecom_*`, `quotes`, `quote_items`, `v_sales_summary`, `/orders`, `/quotes` |
| `05-ai-copilot-rag` | Hybrid intent router & local LLM grounding | `< 15ms` deterministic / `<= 15s` warm LLM | [copilot-intent-router-agent](workloads/05-ai-copilot-rag/copilot-intent-router-agent/AGENT.md), [local-llm-grounding-agent](workloads/05-ai-copilot-rag/local-llm-grounding-agent/AGENT.md) | `backend/security/pep.py`, `backend/main.py (/api/)copilot/*`, `src/frontend/components/copilot/CopilotPanel.tsx` |
| `06-modular-fusion-and-ui` | Design preservation, theme & 2-repo fusion | Build-time & CI verification | [ui-shell-and-aesthetic-guardian](workloads/06-modular-fusion-and-ui/ui-shell-and-aesthetic-guardian/AGENT.md), [crm-erp-repo-fusion-architect](workloads/06-modular-fusion-and-ui/crm-erp-repo-fusion-architect/AGENT.md) | `src/frontend/components/shell/CrmShell.tsx`, `src/app/layout.tsx`, `architecture.md`, CI |

---

## Base-1 Security Baseline (Mandatory Across All Workloads)

| Control ID | Security Measure | Current Enforcement in Project | Future CRM + ERP Fusion Requirement |
| :--- | :--- | :--- | :--- |
| **B1-AUTH** | Cryptographic session verification + bot gate | HMAC-SHA256 `crm_rbac_session` cookie/bearer (`rbac.ts`), timing-safe PIN/CAPTCHA checks (`pep.ts`) | Require env-injected `RBAC_SESSION_SECRET`; disable `quick_switch` when `NODE_ENV=production` unless explicit demo flag set |
| **B1-RBAC** | Fail-closed PDP/PEP role enforcement | Server-derived role from `getSessionFromRequest(req)`; never trusts client role headers; `intern < analyst < manager` | Extend `SQL_TEMPLATES` & `RESTRICTED_TOPIC_RULES` for `erp_ledger`, `erp_payroll`, and `erp_suppliers` |
| **B1-PII** | Column projection & field masking | `buildProjectedSql` drops cost/PII columns; `maskEmail` & `maskPhone` in `repositories.ts`; `unit_cost` nulled for `intern` | Enforce unified masking adapter across fused CRM contacts and ERP vendor/employee tables |
| **B1-SQLI** | Zero raw SQL execution + parameter binding | Only allowlisted `SQL_TEMPLATES` via `/api/copilot/sql`; all CRUD queries bind `?` placeholders | Reject arbitrary SQL strings across ERP import/report builders; enforce schema-qualified views |
| **B1-AUDIT** | Immutable access & denial logging | Append-only `audit_logs` on auth, SQL, Copilot RAG, and 403 audit-log probes (manager-only read) | Add `correlation_id` and `module_origin` (`crm` \| `erp` \| `copilot`) columns |
| **B1-SUPPLY** | Offline/network boundary & SSRF guard | No CDN font fetches in `layout.tsx`; Ollama host constrained to `127.0.0.1:11434` or configured `OLLAMA_URL` with short timeouts | Lock external repo fusion dependencies via lockfile integrity and pinned adapter schemas |
