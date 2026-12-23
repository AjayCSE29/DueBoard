# DueBoard — Development Environment

**Version:** 0.2 (Phase 1)
**Status:** Implemented foundation. Product domain features are not present yet.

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
uv run uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
npm run dev
```

### Endpoints

- `GET http://localhost:8000/health/live` — process liveness; no database dependency.
- `GET http://localhost:8000/health/ready` — real database check; `503` if missing or unavailable.
- `GET http://localhost:8000/docs` — OpenAPI UI in development/test only.

## 4. Local PostgreSQL

`compose.yaml` starts `postgres:16-alpine`, a persistent named volume, a health check, and the init script at `infra/postgres/init/01-roles.sh`.

| Role | Purpose | Notes |
|---|---|---|
| `dueboard_admin` | local bootstrap superuser | Not used by the app or migrations |
| `dueboard_migrator` | owns the `dueboard` database and schema | Used only by Alembic |
| `dueboard_app` | runtime API role | `NOBYPASSRLS`; no schema ownership |

The init script grants the app `USAGE` on `public`, DML on existing tables/sequences, and default privileges for future tables created by the migrator. RLS policies and request-scoped context are added in Phase 2.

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

See [`.env.example`](../.env.example). Phase 1 uses:

| Variable | Purpose |
|---|---|
| `ENVIRONMENT` | `development`, `test`, or `production` |
| `DATABASE_URL` | Runtime PostgreSQL URL for `dueboard_app` |
| `MIGRATION_DATABASE_URL` | Alembic URL for `dueboard_migrator` |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | Bounded readiness/connect timeout |
| `CORS_ORIGINS` | JSON list of explicit browser origins |
| `REQUEST_ID_HEADER` | Correlation header, default `X-Request-ID` |
| `LOG_LEVEL` | Python log level |

`.env` is ignored. `VITE_*` values are public by definition; never put a service-role or AI key there. Supabase and AI placeholders remain for later phases and are not read by Phase 1 code except through future configuration.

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
uv run alembic downgrade base
uv run alembic current
uv run alembic history
```

### Frontend

```bash
cd frontend
npm run format:check
npm run lint
npm run type-check
npm run test
npm run build
```

### Single verification entry point

```bash
./scripts/check.sh
```

The script requires:

- `uv` and `npm` on `PATH`;
- a reachable PostgreSQL database and a configured `MIGRATION_DATABASE_URL` (normally from `.env`);
- no live AI or Supabase credentials.

It runs a frozen backend install, migration upgrade, format/lint/type/test checks, then a clean frontend install, formatting, lint, type-check, tests, and production build. It fails immediately and does not silently skip database checks. It applies the Alembic baseline to the configured development database.

## 7. Money formatting boundary

Authoritative money is integer paise. The frontend utility `frontend/src/lib/money.ts` accepts only non-negative safe-integer paise and rejects floats, negatives, non-finite values, and out-of-range values. It formats display values with BigInt integer division and `Intl.NumberFormat('en-IN')`, so no authoritative arithmetic uses floating-point rupees. The utility is tested in `money.test.ts`.

## 8. CI

`.github/workflows/ci.yml` runs on pushes to `main`/`phase-1/**` and on pull requests:

- **Frontend:** Node 24, `npm ci`, Prettier check, ESLint, TypeScript, Vitest, production build.
- **Backend:** Python 3.13, frozen uv sync, PostgreSQL 16 service, local role bootstrap, Ruff format/lint, strict mypy, Alembic upgrade, pytest.

CI uses ephemeral, non-production credentials and never calls DeepSeek, Supabase, or messaging providers. A push run and a pull-request run both passed on 23 December 2026.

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
| Frontend cannot load | Node 20+ required; use `npm ci` rather than `npm install` for reproducibility |

## 10. Developer security practices

- Never commit `.env`, tokens, keys, dumps, or real student data.
- Use synthetic data only.
- Do not add a production secret to a `VITE_*` variable.
- Review database role separation and error redaction when changing infrastructure code.
- Run `./scripts/check.sh` before pushing; never weaken checks to get green.
