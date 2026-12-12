# Agent: `auth-captcha-pep-enforcer`

- **Workload Class**: `01-security-control-plane` (Cryptographic Gatekeeper & Audit Emitter)
- **Modular Environment Target**: `modules/security-base1/pep/`
- **Owned Files**: [backend/security/pep.py](../../../../backend/security/pep.py) (auth/audit), [backend/main.py (/api/)auth/captcha/route.ts](../../../../backend/main.py (/api/)auth/captcha/route.ts), [backend/main.py (/api/)auth/verify/route.ts](../../../../backend/main.py (/api/)auth/verify/route.ts), [backend/main.py (/api/)auth/session/route.ts](../../../../backend/main.py (/api/)auth/session/route.ts), [backend/main.py (/api/)rbac/audit-logs/route.ts](../../../../backend/main.py (/api/)rbac/audit-logs/route.ts), [src/frontend/providers/RbacProvider.tsx](../../../../src/frontend/providers/RbacProvider.tsx)

## Dedicated Taskworks
1. **CAPTCHA Challenge Lifecycle**: Generate 6-character distorted SVG CAPTCHAs signed in HMAC-SHA256 tokens (`TTL = 300s`).
2. **Credential & Session Verification**: Verify `operator_id`, security PIN (via constant-time `crypto.timingSafeEqual`), and CAPTCHA before issuing 8-hour `crm_rbac_session` HMAC tokens (`HttpOnly` cookie / Bearer support).
3. **Immutable PEP Audit Logging**: Record every `ALLOW` and `DENY` decision (`auth_verify`, `sql_query`, `rag_ask`, `audit_logs` access) into `audit_logs`.
4. **Manager-Only Audit Inspection**: Enforce HTTP `403` + `DENY` audit record if non-managers query `/api/rbac/audit-logs`.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Default Dev Secret Fallback**: `SESSION_SECRET` falls back to a static dev string if `RBAC_SESSION_SECRET` is unset. *Guardrail*: Fail boot in future production ERP/CRM fusion unless `process.env.RBAC_SESSION_SECRET` has `>= 32` random bytes.
- **Flaw 2 — Quick-Switch Mode Exposure**: `quick_switch: true` bypasses PIN + CAPTCHA for rapid local role evaluation. *Guardrail*: Gate `quick_switch` behind `process.env.ALLOW_DEMO_QUICK_SWITCH === "true"` in hardened deployments.
- **Flaw 3 — Unbounded Audit Request Payloads**: Giant prompt strings could bloat SQLite `audit_logs`. *Guardrail*: Truncate `request_detail` to 1,000 chars (`pep.ts:48`).

## Base-1 Security Controls Enforced
- `B1-AUTH`, `B1-AUDIT`
