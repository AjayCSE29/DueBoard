# DueBoard

DueBoard is a fee-operations and payment-reconciliation workspace for independent tutors and small tuition businesses in India. It answers three operational questions:

1. What fees were due?
2. Which payments are confirmed, and which statement transactions remain unmatched?
3. What should the tutor follow up on next?

DueBoard records obligations, imports bank/UPI statement CSVs, proposes evidence-backed matches, and asks a human to confirm every payment. It does **not** process payments, hold funds, collect banking credentials, or treat an AI suggestion as financial truth.

> **Project status: Phase 4H — students, fee structures, obligation materialization, obligation ledger, lifecycle actions, and manual payment recording; Phase 3 shell/demo closeout remains in progress.**
> The responsive authenticated shell, navigation, sign-in, workspace selection/creation, role-aware settings/member management, isolated demo session mode, and honest backend-pending states are implemented. Phase 4A adds the student API; Phase 4B integrates the Students screen with search/filter/pagination, create/edit, details, archive/restore, role-aware controls, and real API-backed state; Phase 4C adds the recurring fee-structure management API; Phase 4D records the accepted period policy; Phase 4E materializes current-plus-next obligations with overlap and reactivation safeguards; Phase 4F adds read-only obligation list/detail APIs backed by PostgreSQL-derived settlement; Phase 4G adds explicit waiver/cancellation transitions with allocation and audit safeguards; Phase 4H adds idempotent manual payment recording with obligation locking, audit, and outbox. Statement imports, reconciliation, allocation reversals, historical backfill, and report APIs remain later milestones. The demo is disabled by default (`DEMO_ENABLED=false`, `VITE_DEMO_ENTRY_ENABLED=false`), has no demo business-data APIs, and is not a complete financial demo. Live Supabase verification was not possible because no project credentials are configured. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Product thesis

> Turn messy student fee records and payment statements into a clear, reviewable fee ledger — with less manual reconciliation and fewer missed follow-ups.

The product wedge is reconciliation: import a messy statement, surface plausible and ambiguous matches with evidence, and keep the tutor in control of every confirmation.

## Implemented foundation

- **Frontend:** React 19, strict TypeScript, Vite, Tailwind CSS 4, React Router, TanStack Query, Supabase JS, React Hook Form + Zod, Vitest, Playwright, Lucide React. The application shell and shared design system are implemented; Recharts remains available for later reports.
- **Backend:** Python 3.13 via uv, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2, Alembic, Psycopg 3, HTTPX, PyJWT with `cryptography`.
- **Database:** PostgreSQL 16 with 16 workspace-scoped business tables, three demo authorization tables, composite workspace foreign keys, explicit constraints/indexes, and reversible migrations through `0005_demo_session_hardening`.
- **Financial model:** integer paise only; obligation lifecycle (`active`, `waived`, `cancelled`) is stored, while settlement (`pending`, `partially_paid`, `paid`) is derived from posted allocations in `fee_obligation_balances`.
- **Students:** workspace-scoped list/search/status filters, bounded pagination, get, create, partial update, archive/restore, trimmed optional fields, and audit events with field-name metadata only. RLS and capability checks enforce owner/admin/tutor writes and viewer reads. The Students screen is connected to the real API with loading/empty/error states and no fabricated financial data.
- **Fee structures:** workspace-scoped recurring templates with list/get/create/partial-update/activate/deactivate. `amount_paise` accepts only authoritative positive BIGINT integers (floats and booleans are rejected); cadence is `monthly`, `quarterly` or `custom`; due day is 1–28. Same-workspace students are enforced, updates validate the resulting complete date range, transitions are idempotent, and every real mutation appends one same-transaction audit event.
- **Fee obligations:** user-triggered materialization generates the current and next complete calendar period for active `monthly`/`quarterly` structures using the workspace timezone. It skips inactive/custom structures and partial periods, applies an audit-derived reactivation boundary, reports exact-existing and non-identical overlapping periods without modifying them, snapshots integer paise, relies on the structured partial unique index for idempotency, and writes one audit event per inserted obligation. Partial periods are returned with explicit `partial_start`/`partial_end`/`partial_start_and_end` reasons and are never inserted or audited. Historical backfill remains pending.
- **Obligation lifecycle:** explicit `active → waived` and `active → cancelled` actions require a trimmed reason and `MANAGE_FEES`, lock the obligation row, reject terminal-state opposites and fully paid waivers, and reject cancellation while posted allocations exist. Waiver persists `waived_reason`; cancellation preserves its reason in append-only audit. Reversed allocations do not block cancellation, existing allocations are never deleted or reversed, and settlement remains view-derived.
- **Manual payments:** `POST /payments/manual` records one manual transaction and one posted allocation against an active obligation. It requires an integer-paise amount, ISO date, optional bounded reference, and `Idempotency-Key`; locks the obligation row; reads `outstanding_paise` from the view; rejects over-allocation, fully paid, waived, and cancelled cases; and writes one audit and outbox event atomically. Same-key replays return the stored response; changed bodies/endpoints conflict. Manual origin is explicit and never presented as bank-verified.
- **Obligation ledger:** read-only list/detail APIs return lifecycle and PostgreSQL-derived settlement values from `fee_obligation_balances`, joined to student name/status without contact/guardian/notes data. Filters cover student, lifecycle, settlement, due-date range, and student status; archived students remain visible by default; pagination is bounded and stable. Settlement is never recalculated or stored in Python. Activation history is ordered by append-only audit sequence, and new activation events capture `clock_timestamp()` after the fee-structure row lock.
- **Tenant security:** RLS on every business table, transaction-local user/workspace context, `dueboard_app` non-owner role with `NOBYPASSRLS`, append-only audit permissions, and owner-only membership writes.
- **Identity and roles:** ES256/RS256 Supabase access-token verification via JWKS. Owner alone manages settings and members; admin/tutor manage business resources; admin can read audit and the member list; viewer is read-only.
- **Endpoints:** `GET /health/live`, `GET /health/ready`, `GET /api/v1/me`, `GET /api/v1/me/workspaces`, `GET /api/v1/workspaces/{id}`, `POST /api/v1/workspaces`, `/api/v1/workspaces/{id}/members` (`GET` owner/admin; `POST`/`PATCH`/`DELETE` owner only), `/api/v1/workspaces/{id}/students` (`GET`/`POST`, `GET`/`PATCH /{student_id}`, `POST /{student_id}/archive`, `POST /{student_id}/restore`), `/api/v1/workspaces/{id}/fee-structures` (`GET`/`POST`, `GET`/`PATCH /{fee_structure_id}`, `POST /{fee_structure_id}/activate`, `POST /{fee_structure_id}/deactivate`, `POST /{fee_structure_id}/materialize`), and `/api/v1/workspaces/{id}/fee-obligations` (`GET`, `GET /{obligation_id}`, `POST /{obligation_id}/waive`, `POST /{obligation_id}/cancel`), `/api/v1/workspaces/{id}/payments/manual` (`POST`). Demo lifecycle: `POST /api/v1/demo/sessions`, `GET|DELETE /api/v1/demo/session`, `POST /api/v1/demo/session/reset` (only when backend demo is enabled).
- **Demo:** isolated, short-lived synthetic session with a PostgreSQL transaction-local context, SHA-256 token hash storage, per-IP/daily/active limits, proxy-aware IP hashing, and a bounded cleanup CLI. The frontend stores the opaque token only in `sessionStorage`, shows a permanent synthetic-data banner, and supports entry, restore, reset, and exit. It never uses Supabase authentication in demo mode. `DEMO_ENABLED=false` by default; no demo business-data or financial workflow endpoints exist.
- **Application shell:** exact desktop navigation (Overview, Students, Fee Ledger, Reconciliation, Reminders, Reports, Settings) and four mobile destinations (Overview, Students, Reconcile, More). Settings includes real workspace identity, owner/admin member visibility, and owner-only member add/update/remove.
- **CI:** frontend lint/typecheck/unit/build and Playwright browser tests, plus backend checks, clean migrations, and tests using the real app role.

Student management APIs/frontend, the recurring fee-structure management API, current-plus-next fee-obligation materialization, read-only obligation list/detail APIs, waiver/cancellation lifecycle actions, and manual payment recording exist. Statement imports, reconciliation, receipts, reminders, reports, the Fee Ledger UI, historical backfill, allocation reversals, and AI APIs do not exist yet. The other financial screens remain backend-pending and show no fabricated data. Membership management exists within the identity boundary.

## Repository layout

```
DueBoard/
  frontend/                     React 19 + Vite shell, routes, design system, auth, Playwright tests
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
  docs/                         product, architecture, security, testing, roadmap, ADRs, Phase 3 evidence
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
npx playwright install chromium   # browser verification; requires local backend/PostgreSQL
npm run dev
```

Set the public frontend variables from `.env.example`: `VITE_API_BASE_URL`,
`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and optionally
`VITE_DEMO_ENTRY_ENABLED=true` to expose the frontend demo entry. `VITE_API_BASE_URL` is required
in both modes. Normal sign-in requires Supabase; demo mode does not. Missing API configuration
blocks both modes; missing Supabase configuration only blocks normal sign-in. The frontend never
fabricates a login or a demo token.

To try the isolated synthetic demo locally, set backend `DEMO_ENABLED=true` and a strong
`DEMO_IP_HASH_SECRET`, then set frontend `VITE_DEMO_ENTRY_ENABLED=true`. Supabase configuration is
not required for demo mode. Both flags remain false in normal defaults; the demo exposes no student,
fee, payment, reconciliation, receipt, reminder, report, or AI workflow.

Check the foundation:

```bash
curl -i http://localhost:8000/health/live
curl -i http://localhost:8000/health/ready
```

Authentication requires a Supabase project with asymmetric signing enabled. Configure `SUPABASE_URL`; the issuer and JWKS URL are derived and validated. Without a project, the auth endpoints return `503 auth_unavailable`; health endpoints remain up.

Run every check (requires PostgreSQL, both database URLs, and Playwright Chromium):

```bash
./scripts/check.sh
```

Browser evidence is in [`docs/evidence/phase3/`](docs/evidence/phase3/README.md) and
[`docs/evidence/phase3c/`](docs/evidence/phase3c/README.md). The demo Playwright project uses a real
local FastAPI backend and PostgreSQL; normal authenticated browser tests still use a test-only
Supabase-compatible session and intercepted identity API.

## Money

Authoritative amounts are integer paise. The frontend display helper accepts only non-negative safe-integer paise and formats with BigInt integer arithmetic plus `Intl.NumberFormat('en-IN')`; no authoritative arithmetic uses floating-point rupees. Backend money columns are `BIGINT` with positivity checks. The fee-structure API accepts integer paise directly and rejects float, boolean, zero, negative and out-of-BIGINT amounts rather than converting rupees.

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
- Student management, recurring fee-structure templates, current-plus-next obligation materialization, read-only obligation ledger APIs, waiver/cancellation lifecycle actions, and manual payment recording are implemented for the current backend contract. Historical backfill, statement-import reconciliation, allocation reversal APIs, reports, and Fee Ledger frontend screens are not implemented; manual payments are never presented as bank-verified, and no reconciliation results or reports are fabricated.
- Public demo access is disabled by default. The demo session API and frontend mode exist, but `DEMO_ENABLED=false` and `VITE_DEMO_ENTRY_ENABLED=false` are the normal defaults. ADR 0019 remains Proposed pending security review.
- Demo business-data APIs, reconciliation confirmation, allocations, receipts, reminders, reports, and AI are not implemented. Demo screens explicitly show backend-pending states and no fabricated financial data.
- Normal authenticated browser tests use a test-only Supabase-compatible session and intercepted same-origin API; they do not verify live Supabase issuance. The demo Playwright project uses the real local backend/PostgreSQL.
- The production build warns that the main JavaScript chunk exceeds 500 kB; route-level code splitting is a follow-up.
- Demo session issuance has database-backed per-IP/daily/active limits. Ordinary authenticated API routes do not yet have application-level rate limiting or quotas.

## Secrets

Never commit credentials. `.env` is ignored; [`.env.example`](.env.example) contains development-only defaults and placeholders. Supabase service-role and AI keys are server-only and must never appear in frontend bundles, logs, commits, or documentation.

## License

No license has been selected yet. Until one is added, the repository is not licensed for redistribution.
