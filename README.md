# DueBoard

DueBoard is a fee-operations and payment-reconciliation workspace for independent tutors and small tuition businesses in India. It answers three operational questions:

1. What fees were due?
2. Which payments are confirmed, and which statement transactions remain unmatched?
3. What should the tutor follow up on next?

DueBoard records obligations, imports bank/UPI statement CSVs, proposes evidence-backed matches, and asks a human to confirm every payment. It does **not** process payments, hold funds, collect banking credentials, or treat an AI suggestion as financial truth.

> **Project status: Phase 2 — database, authentication, and tenant isolation.**
> The workspace schema, tenant-aware constraints, derived settlement view, RLS, Supabase JWKS verification, role-based workspace authorization, identity endpoints, synthetic demo seed, and audit/outbox helpers are implemented and verified locally and in CI. Financial workflows and product screens are not implemented yet. Live Supabase JWKS verification was not possible because no project credentials are configured. See [`docs/ROADMAP.md`](docs/ROADMAP.md) for evidence and phase gates.

## Product thesis

> Turn messy student fee records and payment statements into a clear, reviewable fee ledger — with less manual reconciliation and fewer missed follow-ups.

The product wedge is reconciliation: import a messy statement, surface plausible and ambiguous matches with evidence, and keep the tutor in control of every confirmation.

## Implemented foundation

- **Frontend:** React 19, strict TypeScript, Vite, Tailwind CSS 4 via `@tailwindcss/vite`, ESLint flat config, Prettier, Vitest, Recharts, Lucide React. A minimal boot screen and tested integer-paise formatter exist; product screens are Phase 3.
- **Backend:** Python 3.13 via uv, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2, Alembic, Psycopg 3, HTTPX, PyJWT with `cryptography`.
- **Database:** PostgreSQL 16 with 16 workspace-scoped business tables, composite workspace foreign keys, explicit constraints/indexes, and migrations `0002_identity_schema` and `0003_owner_membership`.
- **Financial model:** integer paise only; obligation lifecycle (`active`, `waived`, `cancelled`) is stored, while settlement (`pending`, `partially_paid`, `paid`) is derived from posted allocations in `fee_obligation_balances`.
- **Tenant security:** RLS on every business table, transaction-local user/workspace context, `dueboard_app` non-owner role with `NOBYPASSRLS`, append-only audit permissions, and owner-only membership writes.
- **Identity and roles:** ES256/RS256 Supabase access-token verification via JWKS. Owner alone manages settings and members; admin/tutor manage business resources; admin can read audit and the member list; viewer is read-only.
- **Endpoints:** `GET /health/live`, `GET /health/ready`, `GET /api/v1/me`, `GET /api/v1/me/workspaces`, `GET /api/v1/workspaces/{id}`, `POST /api/v1/workspaces`, and `/api/v1/workspaces/{id}/members` (`GET` owner/admin; `POST`/`PATCH`/`DELETE` owner only).
- **Demo:** deterministic synthetic `demo.v1` workspace with students, fee structures, obligations, statement import, transactions, and a candidate. It is reset-only and hidden from ordinary tenant access.
- **CI:** frontend and backend checks, clean database migration, and tests using the real app role.

No student, fee, payment, import, reconciliation, receipt, reminder, or AI API exists yet. Tables are in place; workflows are not. Membership management exists within the identity boundary.

## Repository layout

```
DueBoard/
  frontend/                     React 19 + Vite foundation
  backend/
    app/
      api/                      health and versioned identity routes
      auth/                     JWKS verification and bearer dependency
      core/                     settings, errors, request IDs, payload safety
      db/                       models registry, sessions/context, seed, migrations
      domain/                   identity, students, fees, imports, reconciliation,
                                payments, notifications, audit, outbox, ai, idempotency
    tests/                      unit, API, JWT, constraint, seed, RLS integration tests
  compose.yaml                  PostgreSQL 16 and local roles
  infra/postgres/init/          development role bootstrap
  scripts/check.sh              full local verification
  docs/                         product, architecture, security, testing, roadmap, ADRs
  .github/workflows/ci.yml      GitHub Actions
  AGENTS.md                     permanent engineering instructions
```

## Quick start

Prerequisites: Node 20+ and npm, uv, and Docker with Compose (or Podman). Verified locally with Node 24, npm 11, uv 0.13, and PostgreSQL 16.

```bash
cp .env.example .env
docker compose up -d postgres

cd backend
uv sync --python 3.13
uv run alembic upgrade head
uv run alembic check
uv run python -m app.db.seed          # idempotent synthetic demo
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

Authentication requires a Supabase project with asymmetric signing enabled. Configure `SUPABASE_URL`; the issuer and JWKS URL are derived and validated. Without a project, the auth endpoints return `503 auth_unavailable`; health endpoints remain up.

Run every check (requires PostgreSQL and both database URLs):

```bash
./scripts/check.sh
```

## Money

Authoritative amounts are integer paise. The frontend display helper accepts only non-negative safe-integer paise and formats with BigInt integer arithmetic plus `Intl.NumberFormat('en-IN')`; no authoritative arithmetic uses floating-point rupees. Backend money columns are `BIGINT` with positivity checks.

## Documentation

| Document | Purpose |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Permanent implementation rules for engineers and agents |
| [`docs/PRODUCT_SPEC.md`](docs/PRODUCT_SPEC.md) | Problems, users, journeys, requirements, scope |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System structure, authentication, RLS, data flows |
| [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) | Implemented schema, constraints, derived settlement |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model, auth/RLS controls, known gaps |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Reproducible local environment and commands |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy, matrices, executed evidence |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, dependencies, acceptance criteria, status |
| [`docs/DECISIONS/`](docs/DECISIONS/) | Architecture decision records |

## Deployment

The MVP deployment target is Vercel (frontend), Railway (API and worker), and Supabase (database, auth, storage). Deployment is not configured yet. The homelab, K3s, Kafka, Valkey, and observability profile remains deferred to Phase 10 and must not be required for the public demo.

## Known limitations

- Live Supabase JWKS verification has not been executed; tests use generated keys and mocked JWKS.
- A Supabase project using only legacy HS256 signing cannot use this JWKS-only verifier; enable asymmetric signing.
- Owner-only member add/update/remove is implemented; admin has read-only member visibility. A direct owner-role SQL client could still remove the final owner because the last-owner guard is service-level.
- No financial/product API, worker consumer, upload path, or frontend product screens exist yet.
- No rate limiting or application-level quotas are implemented in this phase.

## Secrets

Never commit credentials. `.env` is ignored; [`.env.example`](.env.example) contains development-only defaults and placeholders. Supabase service-role and AI keys are server-only and must never appear in frontend bundles, logs, commits, or documentation.

## License

No license has been selected yet. Until one is added, the repository is not licensed for redistribution.
