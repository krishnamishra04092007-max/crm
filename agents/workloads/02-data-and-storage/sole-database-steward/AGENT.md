# Agent: `sole-database-steward`

- **Workload Class**: `02-data-and-storage` (Single-Writer SQLite WAL & Schema Steward)
- **Owned Files**: [database/diagnostics.py](../../../../database/diagnostics.py), [database/schema.sql](../../../../database/schema.sql), [database/README.md](../../../../database/README.md), [backend/db/client.py](../../../../backend/db/client.py)

## Dedicated Taskworks
1. **Sole Database Authority**: Own `database/ecommerce_crm.sqlite` as the single authoritative runtime store (`PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON`), supporting `CRM_DB_PATH` override so tests always copy and mutate a temporary DB instead of the real file.
2. **Idempotent Schema Governance**: Keep `backend/db/client.py` DDL synchronized with `database/schema.sql` across all 24 tables and 3 analytical views.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — Legacy `data/` Dual-File Lock Hazard**: Old `data/crm.sqlite*` and `data/ecommerce_crm.sqlite*` files caused confusion over the active datastore. *Current State*: Runtime reads/writes solely via `database/ecommerce_crm.sqlite`; `*.sqlite-wal` / `*.sqlite-shm` are gitignored and `data/` is unused and untracked.
- **Flaw 2 — Wrong Table Column Assumptions**: Earlier queries assumed `ps.rotting_days` on `pipeline_stages` (actually on `pipelines.rotting_days`) and `leads.name` (actually `first_name || ' ' || last_name`). *Guardrail*: All queries are verified against `database/schema.sql`.

## Base-1 Security Controls Enforced
- `B1-SQLI`, `B1-AUDIT`
