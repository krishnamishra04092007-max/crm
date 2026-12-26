# Philco — Frontend Workspace

Philco is a React 19 + TypeScript + Tailwind CSS v4 + Vite frontend with a role-scoped workspace (**Manager**, **HR**, **Intern**) and an integrated Copilot panel (text + manual push-to-talk voice).

By default, it runs in **mock mode** so the demo works standalone with zero backend required. All core actions (login, logout, password changes, HR user provisioning, Copilot queries, and audit logging) already go through a single service adapter at `src/services/philcoApi.ts`.

---

## 1. Run on your own device

### Prerequisites
- **Node.js 20+** (project was built with Node 24) and **npm**

### Steps
1. Copy the project folder to your machine (or clone it from GitHub once pushed).
2. Open a terminal inside the project folder and run:
   ```bash
   npm install
   npm run dev
   ```
3. Open `http://localhost:5174` in your browser.

### Production build test
```bash
npm run build
npm run preview
```
Outputs static files to `dist/`.

### Demo accounts (mock mode only)
All demo accounts use password `12345678` (changeable under **Settings → Profile**):
- `manager@philco.co` — Full access + Preview switcher + **Philco Activity** audit view
- `hr@philco.co` — HR scope + user creation/removal in **Settings → Team**
- `intern@philco.co` — **Task Team 1** only

---

## 2. Put it in Git and create branches

This folder does not have Git initialized yet. To track it and branch safely:

```bash
# Inside the philco folder
git init
git add .
git commit -m "Initial Philco frontend with API service layer"

# Create a branch for backend wiring (or any new feature)
git checkout -b feat/backend-integration
```

To push to GitHub:
1. Create an empty repository on GitHub (without a README or `.gitignore` since both exist here).
2. Run:
   ```bash
   git branch -M main
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```
3. Work on separate branches (e.g., `feat/backend-integration`, `fix/copy-updates`), then merge via pull request.

`.gitignore` is already configured to exclude `node_modules/`, `dist/`, `.env*`, `.DS_Store`, and `*.tsbuildinfo`.

---

## 3. Connect to a real backend

### Step A — Configure `.env.local`
Copy `.env.example` to `.env.local`:
```bash
cp .env.example .env.local
```
Set:
```env
VITE_DATA_MODE=api
VITE_API_BASE_URL=http://localhost:8001/api/philco
```
Restart `npm run dev` (or rebuild `dist/`) after changing `.env.local`.

To verify that mock credentials and `lawFirmDataset.json` are excluded from the API-mode production bundle:
```bash
npm run check:bundle
```

### Step B — Backend REST contract
`src/services/philcoApi.ts` expects these endpoints relative to `VITE_API_BASE_URL` (all requests send `credentials: 'include'`, and attach `Authorization: Bearer <token>` automatically if `/auth/login` returns a `token`):

| Method | Path | Request Body | Response |
|---|---|---|---|
| `POST` | `/auth/login` | `{ email, password, captchaToken? }` | `{ user: AuthAccount, token?: string }` |
| `POST` | `/auth/logout` | — | `204 No Content` |
| `POST` | `/auth/password` | `{ currentPassword, newPassword }` | `{ account?: AuthAccount, error?: string }` |
| `GET` | `/users` | — | `AuthAccount[]` |
| `POST` | `/users` | `{ creatorRole, email, roleLabel, displayName?, password, starterTeam? }` | `{ account?: AuthAccount, error?: string }` |
| `DELETE` | `/users/:email` | — | `204 No Content` |
| `GET` | `/tasks` | — | `TaskItem[]` (scoped server-side by session role) |
| `PATCH` | `/tasks/:id/status` | `{ status }` | `{ id: string, status: TaskStatus }` |
| `GET` | `/workspace` | — | `PhilcoWorkspaceData` (scoped server-side) |
| `POST` | `/copilot/query` | `{ query, taskIds? }` | `CopilotResponse` |
| `GET` | `/audit` | — | `PhilcoAuditEntry[]` |
| `POST` | `/audit` | `Omit<PhilcoAuditEntry, 'id' \| 'timestamp'>` | `PhilcoAuditEntry` |
| `DELETE` | `/audit` | — | `204 No Content` |

Error responses should return JSON `{ "error": "Human-readable message" }` with an appropriate HTTP status code (`400`, `401`, `403`, `404`, `500`).

### Step C — Files involved in the switch
- `src/services/config.ts` — reads `VITE_DATA_MODE` & `VITE_API_BASE_URL`
- `src/services/http.ts` — shared `fetch` wrapper (`credentials: 'include'`, bearer token hook, timeout, `ApiError`)
- `src/services/philcoApi.ts` — single `mockPhilcoApi` / `httpPhilcoApi` adapter
- Already wired to `philcoApi`:
  - `src/App.tsx` (login, logout, blocker audit logging)
  - `src/components/PhilcoCopilot.tsx` (Copilot queries & audit logging)
  - `src/components/ui/corbel-sales-dashboard.tsx` (HR create/remove user, password change)
  - `src/components/ui/philco-activity-view.tsx` (audit log read in API mode & reset)

### Step D — Remaining mock reads to swap once endpoints are live
These read `src/data/lawFirmDataset.json` synchronously for instant demo rendering:
- `src/components/ui/law-firm-views.tsx` — replace direct `LAW_FIRM_DATASET` reads with `philcoApi.getWorkspaceData(role)`
- `src/components/ui/corbel-sales-dashboard.tsx` — load initial tasks from `philcoApi.listTasks(role)`, members from `philcoApi.listAccounts()`, and persist status transitions via `philcoApi.updateTaskStatus(id, status)`
- `src/App.tsx` — replace the login email autocomplete / session-restore lookup (`getAllAccounts()`) with a backend `/auth/me` session check

---

## 4. Security checklist before production
- Move real firm data **completely off the frontend bundle** (delete `src/data/lawFirmDataset.json` from client imports).
- Never trust client-sent `role` or `creatorRole` — derive permissions from the verified session cookie or JWT on the backend.
- Hash passwords server-side (Argon2 / bcrypt) and replace the demo `CanvasCaptcha` with server-verified human verification.
- Restrict CORS on your backend to your real frontend origin with `allowCredentials: true`.
- Set `httpOnly`, `Secure`, `SameSite=Lax` on session cookies if using cookie auth.
