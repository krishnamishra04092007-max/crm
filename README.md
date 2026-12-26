# Philco Legal Operations × Copilot

Role-scoped legal operations workspace and RBAC-governed AI Copilot built with **React 19 + TypeScript + Tailwind CSS v4 + Vite** (`philco-frontend/`), **Python FastAPI** (`backend/philco/`, `backend/philco_main.py`), **PostgreSQL 16** (`database/philco-postgres/`), and local **Ollama** (`gemma4:e4b`).

> Note: The old e-commerce CRM Next.js frontend was removed and lives at git tag `crm-ecommerce-v1`. The legacy e-commerce FastAPI backend (`backend/`) and its test suite remain intact.

---

## Architecture Overview

- **Frontend (`philco-frontend/`)**: Vite + React 19 SPA with `httpOnly` cookie session auth (`philco_session`), role-scoped workspace views (**Manager**, **HR**, **Intern**), and the Philco Copilot panel.
- **Philco API (`backend/philco/`, `backend/philco_main.py`)**: FastAPI router under `/api/philco` enforcing role-scoped PostgreSQL queries, append-only audit logging, and grounded Copilot answers.
- **PostgreSQL (`database/philco-postgres/`)**: Role-isolated schema (`philco.*`) with row/table privileges and synthetic legal operations corpus.

---

## Setup & Running

### 1. Environment Variables

Configure these environment variables in your environment or `.env` (refer to `.env.example` and `philco-frontend/.env.example`):

**Backend (`backend/philco/`)**
- `PHILCO_APP_DATABASE_URL`
- `PHILCO_SESSION_SECRET`
- `PHILCO_COOKIE_SECURE`
- `FRONTEND_ORIGIN`
- `PHILCO_SEED_PASSWORD_MANAGER`
- `PHILCO_SEED_PASSWORD_HR`
- `PHILCO_SEED_PASSWORD_INTERN`
- `OLLAMA_URL`
- `CHAT_MODEL`

**Frontend (`philco-frontend/.env.local`)**
- `VITE_DATA_MODE` (`api` or `mock`)
- `VITE_API_BASE_URL`

### 2. Start PostgreSQL & Initialize Schema

```powershell
cd database/philco-postgres
docker compose up -d
python setup.py install
python setup.py migrate
cd ../..
```

### 3. Seed Demo Accounts

```powershell
python -m backend.philco.seed
```

### 4. Install Frontend Dependencies & Run

```powershell
npm --prefix philco-frontend install
npm run dev
```

This starts both the Philco API (`http://localhost:8001`) and the Vite frontend (`http://localhost:5174`) with prefixed logs.

Separate commands:
- `npm run dev:api` — Start only the Philco FastAPI server on port `8001`
- `npm run dev:web` — Start only the Vite frontend on port `5174`
- `npm run build` — Build `philco-frontend/` for production
- `npm run smoke` — Run `scripts/smoke-philco.mjs` against the running API

---

## Testing & Verification

```powershell
python -m unittest discover -s backend/tests -v
npm --prefix philco-frontend run check:bundle
npm run smoke
```
