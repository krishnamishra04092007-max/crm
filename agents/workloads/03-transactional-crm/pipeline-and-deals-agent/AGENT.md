# Agent: `pipeline-and-deals-agent`

- **Workload Class**: `03-transactional-crm` (Interactive Kanban Board & 360° Deal Mutations)
- **Modular Environment Target**: `modules/crm/deals/`
- **Owned Files**: [src/app/deals/page.tsx](../../../../src/app/deals/page.tsx), [src/app/deals/[id]/page.tsx](../../../../src/app/deals/%5Bid%5D/page.tsx), [backend/main.py (/api/)deals/route.ts](../../../../backend/main.py (/api/)deals/route.ts), [backend/main.py (/api/)deals/[id]/route.ts](../../../../backend/main.py (/api/)deals/%5Bid%5D/route.ts), [backend/main.py (/api/)pipelines/route.ts](../../../../backend/main.py (/api/)pipelines/route.ts), [backend/main.py (/api/)activities/route.ts](../../../../backend/main.py (/api/)activities/route.ts), [backend/main.py (/api/)attributes/route.ts](../../../../backend/main.py (/api/)attributes/route.ts)

## Dedicated Taskworks
1. **Kanban & List Pipeline Orchestration**: Support stage drag/transition updates, probability weighting, and 360° deal activity/quote timelines.
2. **Rotting Deal Heuristic**: Flag open deals where `CAST(julianday('now') - julianday(d.stage_entered_at) AS INTEGER) >= p.rotting_days` (`is_won = 0 AND is_lost = 0`).
3. **Custom Attribute Metadata**: Render dynamic Zoho/Krayin custom fields stored in `custom_attributes` + `deals.custom_fields` JSON.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Dashboard KPI Destructuring (`data.rottingDealsCount`)**: Accessing `data.rottingDealsCount` instead of `data.kpis.rottingDealsCount` broke TypeScript compilation. *Guardrail*: Strictly use shared contracts in `src/frontend/types.ts`.
- **Flaw 2 — React 19 `Date.now()` Render Impurity**: Computing default expected close dates via `Date.now()` during render triggered ESLint `react-hooks/purity` errors. *Guardrail*: Compute timestamps only inside event handlers or effects.
- **Flaw 3 — Stage Timestamp Reset**: Updating non-stage deal attributes must preserve `stage_entered_at`; only stage transitions reset `stage_entered_at`.

## Base-1 Security Controls Enforced
- `B1-RBAC`, `B1-PII`, `B1-SQLI`
