# Agent: `rbac-pdp-guardian`

- **Workload Class**: `01-security-control-plane` (Fail-Closed Policy Decision Point, `< 2ms` CPU-only)
- **Modular Environment Target**: `modules/security-base1/pdp/`
- **Owned Files**: [backend/security/pdp.py](../../../../backend/security/pdp.py), [backend/main.py (/api/)rbac/matrix/route.ts](../../../../backend/main.py (/api/)rbac/matrix/route.ts), [src/app/rbac/page.tsx](../../../../src/app/rbac/page.tsx)

## Dedicated Taskworks
1. **Role Hierarchy Governance**: Maintain canonical role definitions (`intern`, `analyst`, `manager`), allowed RAG document scopes (`RAG_DOC_TYPES_BY_ROLE`), and schema relation allowlists (`SCHEMA_RELATIONS_BY_ROLE`).
2. **Topic Deny-List Enforcement**: Evaluate incoming natural-language queries against `RESTRICTED_TOPIC_RULES` before any retrieval or LLM prompt construction occurs.
3. **Allowlisted SQL Projection**: Map analytical `query_id` templates (`SQL_TEMPLATES`) into exact per-role SQL `SELECT` projections (`buildProjectedSql`) so sensitive columns (`unit_cost`, `gross_profit`, customer PII, payments) never leave SQLite for unauthorized roles.
4. **Future ERP Extension**: Add PDP rules for ERP accounting ledgers, purchase orders, supplier contracts, and cost centers prior to dual-repo fusion.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Implicit Client Role Trust**: Returning/switching roles in the UI must never allow client requests to pass an unchecked `role` body field. *Guardrail*: Every API route derives role strictly from `getSessionFromRequest(req)` HMAC token.
- **Flaw 2 — SQL Template Fallthrough Leakage**: Earlier `enforceRagAsk` defaulted unmatched prompts to `monthly_revenue_trend`, bypassing intent precision. *Guardrail*: SQL projection only executes on explicit template match (`matchSqlTemplateForQuestion`) AND passes `evaluateSqlAccess`.
- **Flaw 3 — Broad Regex False Positives/Negatives**: Substring matches in topic rules can accidentally block benign nouns or miss plural forms. *Guardrail*: Use `\b(...)\b` word-boundary assertions in `RESTRICTED_TOPIC_RULES` and cover singular/plural aliases.
- **Flaw 4 — Fusion Drift Between CRM & ERP Policies**: Fusing an external ERP repo introduces new routes that lack RBAC checks. *Guardrail*: Deny-by-default wrapper required on every `/api/erp/*` handler.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`
