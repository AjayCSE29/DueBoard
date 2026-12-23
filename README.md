# DueBoard

DueBoard is a fee-operations and payment-reconciliation workspace for independent tutors and small tuition businesses in India. It answers three operational questions:

1. What fees were due?
2. Which payments are confirmed, and which statement transactions remain unmatched?
3. What should the tutor follow up on next?

DueBoard records obligations, imports bank/UPI statement CSVs, proposes evidence-backed matches, and asks a human to confirm every payment. It does **not** process payments, hold funds, collect banking credentials, or treat an AI suggestion as financial truth.

> **Project status: Phase 1 — engineering foundation.**
> The frontend shell, API foundation, health endpoints, PostgreSQL development environment, Alembic baseline, and CI configuration exist and are verified locally and in GitHub Actions. No business domain, authentication, or financial workflows are implemented yet. See [`docs/ROADMAP.md`](docs/ROADMAP.md) for phase gates and evidence.

## Product thesis

> Turn messy student fee records and payment statements into a clear, reviewable fee ledger — with less manual reconciliation and fewer missed follow-ups.

The product wedge is reconciliation: import a messy statement, surface plausible and ambiguous matches with evidence, and keep the tutor in control of every confirmation.

## Current foundation

- **Frontend:** React 19, strict TypeScript, Vite, Tailwind CSS 4 via `@tailwindcss/vite`, ESLint flat config, Prettier, Vitest, Recharts, Lucide React.
- **Backend:** Python 3.13 via uv, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2, Alembic, Psycopg 3, HTTPX, Uvicorn.
- **Database:** PostgreSQL 16 via `compose.yaml`, with separate `dueboard_migrator` and `dueboard_app` (`NOBYPASSRLS`) roles.
- **API foundation:** `/health/live`, `/health/ready`, request IDs, consistent error envelope, redacted failures, restrictive CORS.
- **Migrations:** an empty `0001_baseline` Alembic revision with an independent `MIGRATION_DATABASE_URL`.
- **CI:** GitHub Actions for frontend checks, backend checks, and an Alembic upgrade against PostgreSQL 16.

Planned next: database schema, workspace membership, Supabase token verification, and tenant isolation (Phase 2). AI, reconciliation, and financial workflows remain unimplemented.

## Repository layout

```
DueBoard/
  frontend/                 React 19 + Vite application and money-formatting tests
  backend/
    app/
      api/                 health and versioned API routers
      core/                typed settings, errors, request IDs
      db/                  engine/session module and Alembic migrations
    tests/                 API, health, error, and configuration tests
  compose.yaml             PostgreSQL 16 with migration/app roles
  infra/postgres/init/     development-only role bootstrap
  scripts/check.sh         full local verification
  docs/                    product, architecture, security, testing, roadmap, ADRs
  .github/workflows/ci.yml GitHub Actions CI
  AGENTS.md                permanent engineering instructions
```

## Quick start

Prerequisites: Node 20+ and npm, uv, and Docker with Compose (or Podman). Verified locally with Node 24, npm 11, uv 0.13, and PostgreSQL 16.

```bash
cp .env.example .env
docker compose up -d postgres

cd backend
uv sync --python 3.13
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

cd ../frontend
npm ci
npm run dev
```

Check the foundation:

```bash
curl -i http://localhost:8000/health/live
curl -i http://localhost:8000/health/ready
```

Run every check (requires PostgreSQL and a configured `MIGRATION_DATABASE_URL`):

```bash
./scripts/check.sh
```

## Documentation

| Document | Purpose |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Permanent implementation rules for engineers and agents |
| [`docs/PRODUCT_SPEC.md`](docs/PRODUCT_SPEC.md) | Problems, users, journeys, requirements, scope |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System structure, module boundaries, data flows |
| [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) | Target entities, relationships, financial invariants |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model and security controls |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Reproducible local environment and commands |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy, invariants, CI gates, evidence |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, dependencies, acceptance criteria, status |
| [`docs/DECISIONS/`](docs/DECISIONS/) | Architecture decision records |

## Deployment

The MVP deployment target is Vercel (frontend), Railway (API and worker), and Supabase (database, auth, storage). Deployment is not configured in Phase 1. The homelab, K3s, Kafka, Valkey, and observability profile remains deferred to Phase 10 and must not be required for the public demo.

## Secrets

Never commit credentials. `.env` is ignored; [`.env.example`](.env.example) contains development-only defaults and placeholders. DeepSeek and Supabase service-role keys are server-only and must never appear in frontend bundles, logs, commits, or documentation.

## License

No license has been selected yet. Until one is added, the repository is not licensed for redistribution.
