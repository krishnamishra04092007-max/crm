# Agent: `sole-database-steward`

- **Workload Class**: `02-data-and-storage` (Single-Writer SQLite WAL & Schema Steward)
- **Modular Environment Target**: `database/` + `modules/shared-kernel/db/`
- **Owned Files**: [database/diagnostics.py](../../../../database/diagnostics.py), [database/schema.sql](../../../../database/schema.sql), [database/README.md](../../../../database/README.md), [backend/db/client.py](../../../../backend/db/client.py), [src/types/node-sqlite.d.ts](../../../../src/types/node-sqlite.d.ts)

## Dedicated Taskworks
1. **Sole Database Authority**: Own `database/ecommerce_crm.sqlite` as the single authoritative runtime store (`PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON`).
2. **Idempotent Schema Governance**: Keep `backend/db/client.py` DDL synchronized with `database/schema.sql` across all 24 tables and 3 analytical views.
3. **Fusion Schema Isolation**: Reserve table namespaces (`ecom_*`, `erp_*`, CRM core) so merging the external ERP repo attaches clean foreign keys without table collisions.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Legacy `data/` Dual-File Lock Hazard (Windows/OneDrive)**: Leaving an active `next dev` server open locked `data/crm.sqlite*` and `data/ecommerce_crm.sqlite*` with `IOException` during cleanup. *Guardrail*: Consolidated active path exclusively to `database/ecommerce_crm.sqlite`; document process-stop protocol before unlinking old files.
- **Flaw 2 — Node 24 `node:sqlite` Missing TypeScript Declarations**: `@types/node@^20` lacks `node:sqlite` types (`TS2307`). *Guardrail*: Maintain `src/types/node-sqlite.d.ts` until `@types/node` upgrades cleanly.
- **Flaw 3 — Wrong Table Column Assumptions**: Earlier queries assumed `ps.rotting_days` on `pipeline_stages` (actually on `pipelines.rotting_days`) and `leads.name` (actually `first_name || ' ' || last_name`). *Guardrail*: All queries must be verified against `database/schema.sql`.

## Base-1 Security Controls Enforced
- `B1-SQLI`, `B1-AUDIT` (append-only log schema preservation)
