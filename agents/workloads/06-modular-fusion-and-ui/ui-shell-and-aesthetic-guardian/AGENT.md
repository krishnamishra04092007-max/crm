# Agent: `ui-shell-and-aesthetic-guardian`

- **Workload Class**: `06-modular-fusion-and-ui` (Design-System Continuity & React 19 Compliance)
- **Modular Environment Target**: `modules/ui-shell/`
- **Owned Files**: [src/app/layout.tsx](../../../../src/app/layout.tsx), [src/app/globals.css](../../../../src/app/globals.css), [src/frontend/components/shell/CrmShell.tsx](../../../../src/frontend/components/shell/CrmShell.tsx), [src/frontend/components/copilot/CopilotPanel.tsx](../../../../src/frontend/components/copilot/CopilotPanel.tsx), [src/app/page.tsx](../../../../src/app/page.tsx)

## Dedicated Taskworks
1. **Aesthetic Preservation**: Maintain the `#f7f8fa` neutral canvas, slim left white icon rail with amber brand badge, top bar (`Search... ⌘K`, notifications, yellow role avatar), dashboard waterfall/breakdown/donut cards, and docked right-side Copilot panel.
2. **Brand Token Abstraction (Future CRM+ERP Branding)**: Isolate logo badge, brand name, and accent palette tokens so upcoming repository branding changes apply cleanly without altering layout structure or existing component functionality.
3. **Offline-Resilient Asset Pipeline**: Keep system font stacks local in `globals.css` with zero remote font CDN calls during build.

## Documented Project Flaws & Guardrails ("By-Flaws")
- **Flaw 1 — `next/font/google` Offline Build Failure**: Calling `Geist` / `Inter` via `next/font/google` failed `next build` in sandboxed/offline environments. *Guardrail*: Removed remote Google font imports from `src/app/layout.tsx`.
- **Flaw 2 — React 19 / Next.js 16 ESLint Hook Rules**: Synchronous `setState` inside `useEffect` and `Date.now()` in render failed `npm run lint`. *Guardrail*: Use async promise callbacks inside effects and `useRef` counters (`msgSeqRef`) during events.

## Base-1 Security Controls Enforced
- `B1-SUPPLY` (zero external font/script CDNs), `B1-PII` (UI renders only server-masked/projected payloads)
