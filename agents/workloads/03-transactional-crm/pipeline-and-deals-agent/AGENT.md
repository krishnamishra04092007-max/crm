# Agent: `pipeline-and-deals-agent`

- **Workload Class**: `03-transactional-crm` (Interactive Kanban Board & 360° Deal Mutations)
- **Owned Files**: [src/app/deals/page.tsx](../../../../src/app/deals/page.tsx), [src/app/deals/[id]/page.tsx](../../../../src/app/deals/%5Bid%5D/page.tsx), [backend/api/deals.py](../../../../backend/api/deals.py), [backend/api/pipelines.py](../../../../backend/api/pipelines.py), [backend/api/activities.py](../../../../backend/api/activities.py), [backend/api/attributes.py](../../../../backend/api/attributes.py)

## Dedicated Taskworks
1. **Kanban & List Pipeline Orchestration**: Support stage transitions, probability weighting, and 360° deal timelines (with `quotes` omitted/empty in `/api/deals/{deal_id}` for `intern`).
2. **Rotting Deal Heuristic**: Flag open deals past `pipelines.rotting_days` (`is_won = 0 AND is_lost = 0`).
3. **Activity & Quote Privacy**: Mask `subject`/`description` PII in activities (`mask_activity`) and enforce PDP read/write rules across deals, pipelines, activities, and attributes.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Dashboard KPI Destructuring (`data.rottingDealsCount`)**: Accessing `data.kpis.rottingDealsCount` strictly follows `src/frontend/types.ts`.
- **Flaw 2 — Unauthenticated Mutations & Activity PII**: All `/api/pipelines`, `/api/activities`, `/api/attributes`, and `/api/deals` routes require verified sessions and PDP checks.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`
