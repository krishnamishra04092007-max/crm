# Agent: `rbac-pdp-guardian`

- **Workload Class**: `01-security-control-plane` (Fail-Closed Policy Decision Point)
- **Owned Files**: [backend/policy/pdp/roles.py](../../../../backend/policy/pdp/roles.py), [backend/policy/pdp/rag_rules.py](../../../../backend/policy/pdp/rag_rules.py), [backend/policy/pdp/sql_rules.py](../../../../backend/policy/pdp/sql_rules.py), [backend/policy/pdp/crm_rules.py](../../../../backend/policy/pdp/crm_rules.py), [backend/api/rbac.py](../../../../backend/api/rbac.py), [src/app/rbac/page.tsx](../../../../src/app/rbac/page.tsx)

## Dedicated Taskworks
1. **Role Hierarchy Governance**: Maintain canonical role definitions (`intern`, `analyst`, `manager`), PIN-safe `ROLE_PROFILES`, allowed RAG document scopes (`RAG_DOC_TYPES_BY_ROLE`), schema relations (`SCHEMA_RELATIONS_BY_ROLE`), and CRUD resource matrix (`CRM_PERMISSIONS`).
2. **Input & Output Topic/Leak Policies**: Evaluate incoming prompts against `RESTRICTED_TOPIC_RULES`, ingestion sources against `evaluate_ingestion_document`, and candidate responses against `evaluate_rag_output` (`OUTPUT_RESTRICTED_PATTERNS`, email/phone regexes, table-column and RAG-hit checks).
3. **Allowlisted SQL Column Authority**: Define per-role projected columns in `SQL_ACCESS_RULES` (`backend/policy/pdp/sql_rules.py`) as the single source of truth; `backend/query/context.py` builds SQL strictly from PDP-approved columns.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Implicit Client Role Trust**: Every authenticated API route derives caller role strictly from the verified HMAC session in `require_session` / `authorize_request`.
- **Flaw 2 — SQL Template Fallthrough Leakage**: `enforce_rag_ask` only executes SQL projection on explicit template match AND `evaluate_sql_access`.
- **Flaw 3 — Broad Regex False Positives & Pattern Limits**: Use `\b(...)\b` boundaries in `RESTRICTED_TOPIC_RULES` and `OUTPUT_RESTRICTED_PATTERNS`. *Known Limit*: Output PEP is pattern/column/hit-based, not a semantic classifier.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`
