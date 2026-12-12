# Agent: `leads-and-conversion-agent`

- **Workload Class**: `03-transactional-crm` (Interactive OLTP Lead Intake & Atomic Conversion)
- **Owned Files**: [src/app/leads/page.tsx](../../../../src/app/leads/page.tsx), [backend/api/leads.py](../../../../backend/api/leads.py), [backend/crm/repositories.py](../../../../backend/crm/repositories.py)

## Dedicated Taskworks
1. **Lead Scoring & Status Flow**: Manage B2B inbound leads across `New`, `Contacted`, `Qualified`, `Converted`, and `Disqualified` statuses.
2. **Atomic Lead Conversion**: Convert qualified leads into linked `accounts`, `contacts`, and `deals` inside `/api/leads/{lead_id}/convert`, returning masked `deal` via `get_deal_by_id(..., role=session["role"])`.
3. **Role-Scoped PII Redaction**: Mask lead `email`, `phone`, and `notes` on all read and write responses via `repositories.py` (`mask_lead`).

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Column Name Mismatch (`leads.name` vs `first_name || ' ' || last_name`)**: Queries expecting `leads.name` failed with HTTP 500 SQLite errors. *Guardrail*: Always select `TRIM(first_name || ' ' || last_name) AS name`.
- **Flaw 2 — Unmasked Write Responses**: `POST /api/leads`, `PATCH /api/leads/{id}`, and `/convert` previously returned raw unmasked rows. *Current State*: Masked by caller role in every handler and verified by tests.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`
