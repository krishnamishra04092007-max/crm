# Agent: `auth-captcha-pep-enforcer`

- **Workload Class**: `01-security-control-plane` (Cryptographic Gatekeeper & Audit Emitter)
- **Owned Files**: [backend/policy/pep/session.py](../../../../backend/policy/pep/session.py), [backend/audit/logger.py](../../../../backend/audit/logger.py), [backend/api/auth.py](../../../../backend/api/auth.py), [backend/api/rbac.py](../../../../backend/api/rbac.py), [src/frontend/providers/RbacProvider.tsx](../../../../src/frontend/providers/RbacProvider.tsx)

## Dedicated Taskworks
1. **CAPTCHA Challenge Lifecycle**: Generate 6-character distorted SVG CAPTCHAs backed by a server-side single-use store (`TTL = 300s`); no CAPTCHA code is embedded in tokens or JSON hints.
2. **Credential & Session Verification**: Read PINs from `.env` on the backend (`DEMO_PIN_*`), verify via `hmac.compare_digest` and CAPTCHA before issuing 8-hour `crm_rbac_session` HMAC tokens (`HttpOnly`, `SameSite=lax` cookie + Bearer header).
3. **Immutable PEP Audit Logging**: Record `ALLOW` and `DENY` events (`auth_verify`, `sql_query`, `rag_ask`, `rag_search`, `rag_ingest`, `output_pep`, `audit_logs` probes) into `audit_logs`.
4. **Manager-Only Audit Inspection**: Enforce HTTP `401` (anonymous) / `403` (non-manager) + `DENY` audit record when querying `/api/rbac/audit-logs`.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Missing Startup Secret**: Previously used a fallback secret. *Current State*: Backend fails at startup if `RBAC_SESSION_SECRET` is missing or shorter than 32 bytes.
- **Flaw 2 — Quick-Switch Mode Exposure**: `quick_switch: true` previously minted `manager` without checks. *Current State*: Gated by `ALLOW_DEMO_SWITCH=true` (defaults to `false`, returns `403` when disabled; quick-switch buttons hidden in UI when off).
- **Flaw 3 — Unbounded Audit Request Payloads**: Giant prompt strings could bloat SQLite `audit_logs`. *Guardrail*: Truncate `request_detail` to 1,000 chars in `backend/audit/logger.py`.

## Base-1 Security Controls Enforced
- `B1-AUTH`, `B1-AUDIT`
