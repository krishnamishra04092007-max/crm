# Agent: `leads-and-conversion-agent`

- **Workload Class**: `03-transactional-crm` (Interactive OLTP Lead Intake & Atomic Conversion)
- **Modular Environment Target**: `modules/crm/leads/`
- **Owned Files**: [src/app/leads/page.tsx](../../../../src/app/leads/page.tsx), [backend/main.py (/api/)leads/route.ts](../../../../backend/main.py (/api/)leads/route.ts), [backend/main.py (/api/)leads/[id]/route.ts](../../../../backend/main.py (/api/)leads/%5Bid%5D/route.ts), [backend/main.py (/api/)leads/[id]/convert/route.ts](../../../../backend/main.py (/api/)leads/%5Bid%5D/convert/route.ts), [backend/crm/repositories.py](../../../../backend/crm/repositories.py)

## Dedicated Taskworks
1. **Lead Scoring & Status Flow**: Manage B2B inbound leads across `New`, `Contacted`, `Qualified`, `Converted`, and `Disqualified` statuses.
2. **Atomic Lead Conversion**: Convert qualified leads into linked `accounts`, `contacts`, and `deals` inside `/api/leads/[id]/convert`, recording `converted_deal_id`.
3. **Role-Scoped PII Redaction**: Mask lead `email` and `phone` in repository queries for `intern` and `analyst`.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Column Name Mismatch (`leads.name` vs `first_name || ' ' || last_name`)**: Queries expecting `leads.name` failed with HTTP 500 SQLite errors. *Guardrail*: Always select `TRIM(first_name || ' ' || last_name) AS name`.
- **Flaw 2 — Double-Conversion Duplication Risk**: Clicking convert twice can create duplicate accounts/deals if `converted_deal_id` isn't checked first. *Guardrail*: Enforce idempotency guard (`if (lead.converted_deal_id) return 409`).
- **Flaw 3 — Raw PII Leak on Lower Roles**: Passing raw DB rows directly from API routes bypasses masking. *Guardrail*: Route all reads through `repositories.ts` with server-verified `session.role`.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`
