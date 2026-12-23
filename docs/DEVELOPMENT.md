# DueBoard — Development Environment

**Version:** 0.1 (Phase 0 plan)
**Status:** Target reproducible workflow. The commands become valid when Phase 1 creates the projects; today the repository contains documentation only.

## 1. Verified workstation baseline

Observed on the Phase 0 machine:

| Tool | Version | Notes |
|---|---|---|
| Git | 2.56.1 | SSH remote configured; GitHub CLI authenticated |
| Node.js | 24.22.3 | Node 20+ supported by target stack |
| npm | 11.19.1 | Used for the frontend |
| Python | 3.14.10 (system) | Project pins **3.13**; `uv` provisions it |
| uv | 0.13.10 | Python dependency and interpreter manager |
| Docker | 29.10.1 | Local PostgreSQL and container builds |
| PostgreSQL client | 16.15 | Test database version baseline |

Python 3.13 is required by the stack. Do not rely on the system interpreter; let `uv` install and pin 3.13.

## 2. Toolchain decisions

- **Backend environment:** `uv` with a committed lockfile and Python 3.13.
- **Frontend environment:** npm with `package-lock.json`; Node 20+ (CI uses Node 22 LTS).
- **Local database:** PostgreSQL 16+ via Docker Compose, or a Supabase development project.
- **Formatting/linting:** Ruff (format + lint) for Python; ESLint + Prettier for TypeScript.
- **Type checking:** mypy strict (chosen in Phase 1; keep it strict) or pyright strict — one tool only. This document assumes mypy until an ADR changes it.
- **Frontend tests:** Vitest + Testing Library.
- **Backend tests:** pytest (+ pytest-asyncio), with a real PostgreSQL test database for RLS and constraints.
- **End-to-end:** Playwright against the local stack.

## 3. Target local topology

| Service | Port | Purpose |
|---|---|---|
| Frontend (Vite) | 5173 | React app |
| API (FastAPI/Uvicorn) | 8000 | REST API |
| Worker | — | Outbox consumer process |
| PostgreSQL | 5432 | Local development database |
| Supabase | hosted | Auth/JWKS/Storage integration (or local Supabase CLI where supported) |

The public demo must remain functional when no local or homelab service is required beyond the deployed stack.

## 4. First-time setup (target)

```bash
# 1. Clone
git clone git@github.com:AjayCSE29/DueBoard.git
cd DueBoard

# 2. Environment file
cp .env.example .env
# Fill in local values. Never commit .env.

# 3. Backend
cd backend
uv python install 3.13
uv sync --python 3.13
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# 4. Frontend (separate terminal)
cd frontend
npm ci
npm run dev

# 5. Worker (separate terminal, after migrations)
cd backend
uv run python -m app.worker.main
```

### Local PostgreSQL roles

Create two roles so RLS can be tested honestly:

```sql
CREATE ROLE dueboard_migrator LOGIN PASSWORD 'local-migrator-password';
CREATE ROLE dueboard_app LOGIN PASSWORD 'local-app-password' NOBYPASSRLS;

CREATE DATABASE dueboard OWNER dueboard_migrator;
\c dueboard
GRANT USAGE ON SCHEMA public TO dueboard_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO dueboard_app;
ALTER DEFAULT PRIVILEGES FOR ROLE dueboard_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO dueboard_app;
```

`dueboard_app` is the request-scoped role used with `SET LOCAL app.current_user_id` / `app.current_workspace_id`. `dueboard_migrator` owns schema changes. Never use the Supabase service-role key for ordinary request handling.

## 5. Environment variables

See [`.env.example`](../.env.example) for the full list. Rules:

- `.env` is ignored by Git; only placeholders are committed.
- Anything prefixed `VITE_` is shipped to the browser and is public. Never place the service-role key or AI key in a `VITE_` variable.
- The API key for DeepSeek is server-only and must be present only in the API/worker environment.
- Validate required configuration at startup and fail clearly without printing secret values.

## 6. Common commands (target)

### Backend

```bash
uv run ruff format .
uv run ruff check .
uv run mypy app
uv run pytest
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
uv run alembic downgrade -1
```

### Frontend

```bash
npm run lint
npm run format:check
npm run typecheck
npm run test
npm run build
npm run test:e2e
```

### Full verification

```bash
./scripts/check.sh   # Phase 1 will add this: format, lint, types, tests, build
```

Do not substitute weaker commands or skip failures. If a command is unavailable because a phase has not created it, say so rather than claiming success.

## 7. Database workflow

- All schema changes go through Alembic migrations in `backend/app/db/migrations`.
- Never edit a production database manually.
- Each migration is tested against an empty database and the previous revision.
- Workspace-scoped tables must include RLS policies and isolation tests in the same change.
- Demo seed data is versioned, synthetic, and applied only to a demo workspace.

## 8. Running tests

```bash
# Backend (requires a PostgreSQL test database)
cd backend
uv run pytest -q

# Frontend
cd frontend
npm run test

# End-to-end (requires API + frontend + seeded DB)
npm run test:e2e
```

Tests are deterministic and offline. AI and messaging providers are mocked or replayed. CI never calls live providers.

## 9. CI expectations

GitHub Actions (Phase 1) runs on pull requests and `main`:

1. Backend: install with `uv`, Ruff format check, Ruff lint, mypy, pytest against a PostgreSQL service container, migration upgrade check.
2. Frontend: `npm ci`, ESLint, typecheck, Vitest, production build.
3. Optional E2E job on a seeded ephemeral stack once Phase 5 is stable.
4. Secret scan and dependency audit.

Caches are keyed by lockfiles. CI must not require production secrets.

## 10. Troubleshooting

| Symptom | Check |
|---|---|
| `uv` cannot find Python 3.13 | `uv python install 3.13`, then `uv sync --python 3.13` |
| Database permission errors | Confirm role, database owner, and RLS context; migrations use the migrator role |
| RLS returns no rows | Ensure `SET LOCAL app.current_workspace_id` is set inside the transaction |
| JWT rejected locally | Confirm issuer/audience/JWKS URL match the Supabase project and clock is correct |
| Vite cannot reach API | Check `VITE_API_BASE_URL` and CORS origin |
| AI calls fail | Verify server key and base URL; manual workflows must still work |
| Port in use | Stop the previous process; do not change committed defaults without docs |

## 11. Security practices for developers

- Do not commit `.env`, tokens, keys, database dumps, or real student data.
- Use synthetic data locally and in the demo.
- Review the diff for tenant scoping and audit coverage before committing.
- Run the full check suite before pushing; never disable a check to get green.
- Report suspected credential exposure immediately and rotate the credential.
