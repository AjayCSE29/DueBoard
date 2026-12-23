# DueBoard — Development Environment

**Version:** 0.4 (Phase 3)
**Status:** The authenticated React shell, design system, routes, sign-in, workspace selection/creation, role-aware settings/member management, isolated demo session mode, and Playwright browser tests are implemented. The demo is disabled by default and demo business-data APIs and financial workflows are not present yet.

## 1. Verified workstation baseline

Observed on the Phase 1 machine:

| Tool | Version | Notes |
|---|---|---|
| Git | 2.56.1 | GitHub CLI authenticated |
| Node.js | 24.22.3 | CI uses Node 24 |
| npm | 11.19.1 | Lockfile committed |
| Python | 3.14.10 (system) | Project provisions **3.13.18** with uv |
| uv | 0.13.10 | Interpreter and dependency management |
| PostgreSQL | 16.16 (container) | Verified through Podman with the committed init script |
| Podman | 5.8.9 | Used instead of Docker on the verification machine |

Docker Compose is the documented path. The verification machine's Docker daemon was not running and `docker compose` was unavailable, so PostgreSQL was started with Podman using the same image, environment, port, volume, and init script. `compose.yaml` remains the source of truth for the local topology.

## 2. Toolchain

- **Backend:** Python 3.13 pinned by `backend/.python-version`; dependencies in `backend/uv.lock`; Ruff for format/lint; mypy strict for the app; pytest.
- **Frontend:** npm with `package-lock.json`; ESLint flat config; Prettier; strict TypeScript with `noUncheckedIndexedAccess` and `exactOptionalPropertyTypes`; Vitest; Vite production build.
- **Database:** PostgreSQL 16 with `dueboard_migrator` (schema owner) and `dueboard_app` (`NOBYPASSRLS`).
- **Migrations:** Alembic uses `MIGRATION_DATABASE_URL`, independently from the runtime `DATABASE_URL`.

## 3. First-time setup

```bash
git clone git@github.com:AjayCSE29/DueBoard.git
cd DueBoard

cp .env.example .env
# The committed values are local development defaults only.

docker compose up -d postgres
docker compose ps
```

Wait for the health check, then verify roles:

```bash
PGPASSWORD=dueboard_dev_migrator psql -h 127.0.0.1 -U dueboard_migrator -d dueboard -c 'select current_user;'
PGPASSWORD=dueboard_dev_app psql -h 127.0.0.1 -U dueboard_app -d dueboard -c 'select current_user;'
```

### Backend

```bash
cd backend
uv python install 3.13
uv sync --frozen --python 3.13
uv run alembic upgrade head
uv run alembic check
uv run python -m app.db.seed          # idempotent synthetic demo
uv run uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
npx playwright install chromium   # only needed for browser tests
npm run dev
```

Public frontend configuration: `VITE_API_BASE_URL` is required in both modes. Normal sign-in also
requires `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. Demo mode requires no Supabase settings
when `VITE_DEMO_ENTRY_ENABLED=true`; that flag is only a visibility hint and the backend
`DEMO_ENABLED` remains authoritative. Missing API configuration blocks both modes; missing
Supabase configuration blocks only normal sign-in. No fake login or fake demo session is possible.
Supabase must be configured with asymmetric signing for the backend verifier.

### Endpoints

- `GET http://localhost:8000/health/live` — process liveness; no database dependency.
- `GET http://localhost:8000/health/ready` — real database check; `503` if missing or unavailable.
- `GET http://localhost:8000/docs` — OpenAPI UI in development/test only.
- `GET /api/v1/workspaces/{id}/members` — owner/admin read-only member list.
- `POST|PATCH|DELETE /api/v1/workspaces/{id}/members...` — owner-only membership changes.
- `POST /api/v1/demo/sessions` — demo issuance; `503` unless `DEMO_ENABLED=true`.
- `GET|DELETE /api/v1/demo/session` — demo status/revocation via `X-Demo-Token`.
- `POST /api/v1/demo/session/reset` — atomic revoke and fresh demo session.

## 4. Local PostgreSQL

`compose.yaml` starts `postgres:16-alpine`, a persistent named volume, a health check, and the init script at `infra/postgres/init/01-roles.sh`.

| Role | Purpose | Notes |
|---|---|---|
| `dueboard_admin` | local bootstrap superuser | Not used by the app or migrations |
| `dueboard_migrator` | owns the `dueboard` database and schema | Used only by Alembic |
| `dueboard_app` | runtime API role | `NOBYPASSRLS`; no schema ownership |
| `dueboard_demo_session` | demo session/rate function owner | `NOLOGIN`, `NOBYPASSRLS`, owns no tables |
| `dueboard_demo_provisioner` | demo workspace clone function owner | `NOLOGIN`, `NOBYPASSRLS`, owns no tables |
| `dueboard_demo_cleanup` | demo cleanup function owner | `NOLOGIN`, `NOBYPASSRLS`, owns no tables |
| `dueboard_demo_cleanup_executor` | test/worker cleanup login | Only cleanup-function EXECUTE; no table grants |

The init script grants the app `USAGE` on `public` and default SELECT/INSERT/UPDATE (no DELETE) for future tables; migration `0002_identity_schema` makes grants explicit, revokes DELETE/TRUNCATE and audit updates, enables RLS, and creates the transaction-local context helpers. It also creates the four demo roles, and grants `dueboard_migrator` a `SET`-only, non-inheriting membership in each NOLOGIN function owner for ownership assignment during migrations. Migration `0004_demo_authorization` validates those roles and implements the demo objects. Roles are cluster-scoped, so downgrading `0004` leaves them in place for a safe re-upgrade.

Development passwords live in `.env.example` and are intentionally not production credentials. Change them in a deployed environment; never reuse them.

### Podman alternative (SELinux)

If Docker is unavailable, the same image and script work with Podman. On an SELinux-enforcing host, use `:ro,Z` for the init mount:

```bash
podman run -d --name dueboard-pg \
  -e POSTGRES_USER=dueboard_admin \
  -e POSTGRES_PASSWORD=dueboard_dev_admin \
  -e POSTGRES_DB=postgres \
  -e DB_MIGRATOR_PASSWORD=dueboard_dev_migrator \
  -e DB_APP_PASSWORD=dueboard_dev_app \
  -p 127.0.0.1:5432:5432 \
  -v dueboard_pgdata:/var/lib/postgresql/data \
  -v "$PWD/infra/postgres/init:/docker-entrypoint-initdb.d:ro,Z" \
  postgres:16-alpine
```

Remove the container and its volume to re-run the init script from scratch.

## 5. Environment variables

See [`.env.example`](../.env.example). Current variables include:

| Variable | Purpose |
|---|---|
| `ENVIRONMENT` | `development`, `test`, or `production` |
| `DATABASE_URL` | Runtime PostgreSQL URL for `dueboard_app` |
| `MIGRATION_DATABASE_URL` | Alembic URL for `dueboard_migrator` |
| `DEMO_CLEANUP_DATABASE_URL` | Dedicated cleanup executor URL; used only by the cleanup CLI and tests; required by `scripts/check.sh` |
| `DEMO_ENABLED` | Enables demo endpoints; defaults to `false` |
| `DEMO_TOKEN_TTL_SECONDS` | Demo token lifetime; default/max 1800 |
| `DEMO_IP_HASH_SECRET` | Server-only HMAC key for rate-limit IP hashes |
| `DEMO_TRUSTED_PROXY_CIDRS` | Explicit trusted proxy IPv4/IPv6 CIDRs; empty by default |
| `DEMO_ISSUE_WINDOW_SECONDS` | Per-IP issuance window; default/max 900 |
| `DEMO_ISSUE_PER_IP_LIMIT` | Per-IP issuance limit; default/max 5 |
| `DEMO_MAX_ACTIVE_SESSIONS` | Active demo session limit; default/max 50 |
| `DEMO_DAILY_LIMIT` | Global daily issuance limit; default/max 500 |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | Bounded readiness/connect timeout |
| `CORS_ORIGINS` | JSON list of explicit browser origins |
| `REQUEST_ID_HEADER` | Correlation header, default `X-Request-ID` |
| `LOG_LEVEL` | Python log level |
| `SUPABASE_URL` | Project base URL; issuer/JWKS are derived securely |
| `SUPABASE_JWT_ISSUER` | Optional derived issuer; must match `SUPABASE_URL/auth/v1` |
| `SUPABASE_JWKS_URL` | Optional derived JWKS; must match the project JWKS path |
| `SUPABASE_JWT_AUDIENCE` | Default `authenticated` |
| `SUPABASE_JWKS_TIMEOUT_SECONDS` | Bounded JWKS outbound timeout |
| `SUPABASE_JWKS_CACHE_SECONDS` | JWKS cache lifetime |
| `SUPABASE_JWKS_MIN_REFRESH_SECONDS` | Throttle for unknown-key refresh |

Identity is verified with ES256/RS256 Supabase access tokens. The service-role key is not used for
request authorization. No live Supabase project is configured in the current workspace, so local
and CI authentication tests use generated keys and mocked JWKS responses.

`.env` is ignored. `VITE_*` values are public by definition; never put a service-role, database, cleanup, HMAC, or AI key there. The frontend reads only `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and `VITE_DEMO_ENTRY_ENABLED`; template placeholder values are rejected as missing configuration. Demo mode works without Supabase when the demo flag is true.

## 6. Commands

### Backend

```bash
cd backend
uv run ruff format .
uv run ruff format --check .
uv run ruff check .
uv run mypy app
uv run pytest -q
uv run alembic upgrade head
uv run alembic check
uv run alembic downgrade base
uv run alembic upgrade head
uv run alembic current
uv run alembic history
uv run python -m app.db.seed
uv run python -m app.db.seed --reset
```

### Frontend

```bash
cd frontend
npm run format:check
npm run lint
npm run type-check
npm run test
npm run build
npm run test:e2e
```

`test:e2e` starts Vite on port 4329 and installs no production credentials. It uses a test-only
Supabase-compatible session seeded in browser storage and a same-origin mocked identity API because
no live Supabase project is available in this workspace. It is not a production authentication
bypass.

### Single verification entry point

```bash
./scripts/check.sh
```

The script requires:

- `uv` and `npm` on `PATH`;
- a reachable PostgreSQL database with `DATABASE_URL` (app role), `MIGRATION_DATABASE_URL` (migrator role), and `DEMO_CLEANUP_DATABASE_URL` (cleanup executor test role) configured, normally from `.env`;
- no live AI or Supabase credentials.

It runs a frozen backend install, Alembic upgrade + drift check, Ruff, strict mypy, pytest (including owner-only membership, RLS, and API integration tests as `dueboard_app`), then a clean frontend install, lint/type/tests/build, and Playwright browser tests. Playwright Chromium must be installed. It fails immediately and does not silently skip database checks. It applies migrations to the configured development database.

Playwright starts three local servers: a real FastAPI backend (`DEMO_ENABLED=true` for the test run), a normal authenticated Vite server with fake Supabase configuration, and a demo-only Vite server with no Supabase configuration. The backend runs migrations and uses the configured PostgreSQL URLs. The normal browser suite still intercepts its identity API; the demo suite uses the real session API and PostgreSQL.

## 7. Money formatting boundary

Authoritative money is integer paise. The frontend utility `frontend/src/lib/money.ts` accepts only non-negative safe-integer paise and rejects floats, negatives, non-finite values, and out-of-range values. It formats display values with BigInt integer division and `Intl.NumberFormat('en-IN')`, so no authoritative arithmetic uses floating-point rupees. The utility is tested in `money.test.ts`.

## 8. CI

`.github/workflows/ci.yml` runs on pushes to `main`/`phase-*/**` and on pull requests:

- **Frontend:** Node 24, `npm ci`, Prettier check, ESLint, TypeScript, Vitest, production build, Playwright Chromium install, and browser tests.
- **Backend:** Python 3.13, frozen uv sync, PostgreSQL 16 service, local role bootstrap, Ruff format/lint, strict mypy, Alembic upgrade + drift check, pytest with RLS/API integration tests as `dueboard_app`.

CI uses ephemeral, non-production credentials and never calls DeepSeek, Supabase, or messaging providers. The frontend CI job provisions PostgreSQL, installs the backend, creates local roles, and lets Playwright start the real demo API before running both normal and demo browser projects.

## 9. Troubleshooting

| Symptom | Check |
|---|---|
| `uv` cannot find Python 3.13 | `uv python install 3.13`; confirm `backend/.python-version` |
| PostgreSQL connection refused | `docker compose ps`; wait for health; check port 5432 |
| Init script did not create roles | The volume already existed; remove the container and volume and recreate |
| Alembic says `MIGRATION_DATABASE_URL` is required | Configure it in `.env`; migrations intentionally do not use the runtime role |
| Readiness returns 503 | Check `DATABASE_URL`, database health, and credentials; logs stay redacted |
| CORS blocked | Add the exact frontend origin to `CORS_ORIGINS`; wildcards are rejected |
| Test integration check skipped | `DATABASE_URL` was not configured; `scripts/check.sh` requires it |
| RLS tests see no rows | Confirm the transaction sets `app.current_user_id` / `app.current_workspace_id` |
| `new row violates row-level security` on workspace creation | The creator membership may be missing; use the workspace service and current-user context |
| `MIGRATION_DATABASE_URL` errors | Migrations and seed deliberately use `dueboard_migrator`, never the app role |
| Missing demo role during migration | Recreate the local database so `01-roles.sh` runs, or provision the NOLOGIN/executor roles and migrator memberships with an administrative role |
| Frontend cannot load | Node 20+ required; use `npm ci` rather than `npm install` for reproducibility |
| Browser tests cannot launch | Run `npx playwright install chromium` in `frontend/` |
| Config screen appears | Set `VITE_API_BASE_URL`; also set Supabase values for normal sign-in or `VITE_DEMO_ENTRY_ENABLED=true` for demo-only mode, then restart Vite |
| Demo entry unavailable | Intended: `DEMO_ENABLED=false` by default and the frontend has no demo mode |

## 10. Demo seed/reset

The demo seed is deterministic, synthetic, versioned (`demo.v1`), and uses `is_demo = true`:

```bash
cd backend
uv run python -m app.db.seed          # create if absent; no duplicates
uv run python -m app.db.seed --reset  # recreate only the demo workspace
```

The command refuses to run when `ENVIRONMENT=production` and requires `MIGRATION_DATABASE_URL`.

### Demo cleanup CLI

The cleanup command is intentionally separate and never uses `DATABASE_URL` or migrator credentials:

```bash
cd backend
uv run python -m app.cli.demo_cleanup --batch-size 100
```

It requires `DEMO_CLEANUP_DATABASE_URL`, verifies the session is `dueboard_demo_cleanup_executor`, calls only `app.cleanup_demo_sessions(batch_size)`, accepts a batch size of 1–1000, prints only a sanitized deleted count, and returns nonzero on failure. It is safe to run repeatedly; no scheduler is configured in Phase 3B.

RLS intentionally hides demo rows from ordinary app-role access. Phase 3B adds the server-side demo session API, but `DEMO_ENABLED` is false by default and the frontend has no demo mode or token storage. The frontend therefore shows an honest demo-unavailable state and must not bypass RLS or seed a fake session.

## 11. Developer security practices

- Never commit `.env`, tokens, keys, dumps, or real student data.
- Use synthetic data only.
- Do not add a production secret to a `VITE_*` variable.
- Review database role separation and error redaction when changing infrastructure code.
- Run `./scripts/check.sh` before pushing; never weaken checks to get green.
