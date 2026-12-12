# Agent: `crm-erp-repo-fusion-architect`

- **Workload Class**: `06-modular-fusion-and-ui` (Cross-Repository Fusion & Modular Environment Governance)
- **Modular Environment Target**: Workspace Orchestration (`modules/*`, `database/`, `agents/`, `architecture.md`)
- **Owned Files**: [architecture.md](../../../../architecture.md), [package.json](../../../../package.json), [next.config.ts](../../../../next.config.ts), [tsconfig.json](../../../../tsconfig.json)

## Dedicated Taskworks
1. **Two-Repository Fusion Blueprinting**: Direct the upcoming merge of (a) the custom-branded CRM template repository and (b) the ERP template repository onto this verified Base-1 security, sole `database/`, and Copilot RAG platform.
2. **Modular Boundary Enforcement**: Ensure imported CRM and ERP modules communicate through canonical shared interfaces (`accounts`, `ecom_products`, `quotes`, `ecom_orders`, `rbac`) rather than direct table duplication.
3. **Cross-Repo Verification Gate**: Require `npx tsc --noEmit`, `npm run lint`, `npm run build`, and live `/api/copilot/ask` + RBAC `DENY` checks after every fusion milestone.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — PowerShell 5.1 Command Chaining (`&&`)**: Chaining `tsc && npm run build` failed in Windows PowerShell 5.1. *Guardrail*: Always separate commands with `;` or run sequentially.
- **Flaw 2 — Dual Lock Files / Orphaned Database Artifacts**: Leftover `data/crm.sqlite*` files caused confusion over the active datastore. *Guardrail*: Enforce `database/ecommerce_crm.sqlite` as the sole DB path and stop active servers before removing superseded files.
- **Flaw 3 — External GitHub Clone SSL Errors in Sandboxed Windows**: `git clone` over HTTPS hit `SEC_E_UNTRUSTED_ROOT` on this machine. *Guardrail*: Stage external template zips cleanly or verify certificate store before automated repo ingestion.

## Base-1 Security Controls Enforced
- `B1-AUTH`, `B1-RBAC`, `B1-SUPPLY`, `B1-AUDIT` (unbroken verification & dependency integrity across fused repositories)
