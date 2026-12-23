# DueBoard — Architecture

**Version:** 0.3 (Phase 2)
**Status:** Phase 2 foundation is implemented: all 16 workspace-scoped tables, composite tenant foreign keys, derived settlement view, RLS and append-only audit permissions, Supabase JWKS authentication, workspace membership/capability authorization, identity endpoints, demo seed, and audit/outbox helpers. Financial workflows, imports, reconciliation, AI runtime, and frontend product screens remain later phases. See [`ROADMAP.md`](ROADMAP.md).

## 1. Principles

1. **Modular monolith.** One API deployable, one worker deployable, one frontend. No microservices in the MVP.
2. **PostgreSQL is the source of truth.** Balances, allocations, obligations, receipts, and audit history are derived from it.
3. **Human authority over money.** Deterministic matching proposes; an authorized human confirms.
4. **AI is a bounded assistant.** It explains and drafts through strict schemas; it never mutates financial state.
5. **Portable deployment.** Vercel + Railway + Supabase for the MVP, with adapters so the domain is not coupled to one host.
6. **Explicit domain boundaries.** Modules depend through service interfaces, not cross-module SQL shortcuts.

## 2. System context

```
┌──────────────┐        HTTPS         ┌─────────────────────┐
│ React 19 SPA │ ───────────────────▶ │ FastAPI API         │
│ Vite, TS     │   Bearer access JWT  │ (modular monolith)  │
│ Vercel       │ ◀─────────────────── │ Railway             │
└──────┬───────┘   JSON /api/v1       └──────┬──────────────┘
       │                                     │
       │ Supabase Auth (sign-in, JWT)        │ SQLAlchemy 2 / Psycopg 3
       ▼                                     ▼
┌──────────────┐                     ┌─────────────────────┐
│ Supabase Auth│                     │ PostgreSQL 16+      │
└──────────────┘                     │ Supabase            │
                                     │ RLS + outbox        │
┌──────────────┐                     └──────┬──────────────┘
│ Supabase     │ ◀── private uploads ────────┘
│ Storage      │
└──────────────┘                     ┌─────────────────────┐
                                     │ Worker (Railway)    │
┌──────────────┐                     │ outbox consumer     │
│ DeepSeek via │ ◀── server-only ──── │ reminders, receipts │
│ Token Factory│     HTTPX           └─────────────────────┘
└──────────────┘
```

External services: Supabase (PostgreSQL, Auth, Storage), DeepSeek through the JarvisLabs Token Factory, Vercel, Railway, GitHub. WhatsApp is reached only through a prefilled `wa.me` link in the MVP; no delivery API is integrated.

## 3. Repository structure

Implemented in Phase 1:

```
DueBoard/
  frontend/
    src/
      App.tsx          minimal boot shell, no product screens
      lib/money.ts     tested integer-paise display boundary
      main.tsx
    eslint.config.js
    vite.config.ts
  backend/
    app/
      api/
        health.py      /health/live and /health/ready
        v1/identity.py me, memberships, workspace access/creation
      auth/
        jwt.py         JWKS verification, cache, key rotation
        dependencies.py bearer/current-user dependencies
      core/
        config.py      typed settings and startup validation
        errors.py      error envelope and handlers
        safety.py      audit/outbox payload safety checks
        middleware.py  request ID generation/propagation
        request_context.py
      db/
        base.py        declarative Base and mixins
        models.py      complete model registry
        context.py     transaction-local RLS context
        database.py    lazy engine, sessions, connectivity check
        seed.py        idempotent synthetic demo seed/reset
        migrations/    0001 baseline, 0002 identity schema + RLS
      domain/
        identity/      workspaces, memberships, capabilities, service
        students/      student model
        fees/          structures, obligations, lifecycle model
        imports/       statement imports and imported transactions
        reconciliation/ candidates
        payments/      allocations and receipts
        notifications/ reminders and reminder obligations
        audit/         append-only event model + helper
        outbox/        outbox model + helper
        ai/            agent-run metadata model
        idempotency/   idempotency key model
      main.py          create_app and Uvicorn entry point
    tests/
  compose.yaml         PostgreSQL 16 with migration/app roles
  infra/postgres/init/ role bootstrap
  scripts/check.sh
  .github/workflows/ci.yml
  docs/
```

Planned additions (not present yet):

```
backend/app/
  services/            cross-repository orchestration for financial workflows
  repositories/        typed persistence for reporting and imports
  integrations/        AI provider, storage, messaging link builder
  worker/              outbox consumer
frontend/src/
  app/                 router, providers, layouts
  components/          design-system and shared UI
  features/            product screens
```

Phase 2 adds database models and the identity boundary only. Student, fee, import, payment,
statement parsing, reconciliation, AI, and notification **APIs do not exist yet**; their tables
exist to lock constraints and isolation before workflows are implemented.

### Module boundaries

| Module | Owns | May call |
|---|---|---|
| `identity` | users, workspaces, memberships, role checks | audit |
| `students` | student profiles and archive state | identity, audit |
| `fees` | fee structures, obligations, balance derivation | students, audit |
| `imports` | statement imports, normalization, dedupe, preview/commit | identity, audit, storage |
| `reconciliation` | candidate generation, scoring, confirm/reject | imports, fees, payments, audit |
| `payments` | allocations, reversals, receipts | fees, audit |
| `notifications` | reminder drafts, link generation, outcomes | fees, identity, audit, ai |
| `reporting` | read models and aggregates | fees, payments, imports |
| `audit` | append-only audit records, hash-chain helpers | — |
| `ai` | provider client, agents, schemas, evaluations | read-only services |

Rules:

- Routers parse/validate and delegate. No SQL or business decisions in routers.
- Cross-module writes go through a service function, never a foreign module's repository.
- Read models for reporting may query views but must not mutate.
- Only `payments` creates allocations. Only `reconciliation` changes candidate status. Only `audit` writes audit rows.
- Financial confirmation executes in one database transaction that includes allocation, obligation update, audit, and outbox rows.

## 4. Backend architecture

### 4.0 Implemented foundation (Phases 1–2)

- `core/config.py` loads typed settings with pydantic-settings, validates PostgreSQL URLs and explicit CORS origins, and requires `DATABASE_URL` in production.
- `db/database.py` lazily creates a SQLAlchemy 2 engine, exposes a session factory, checks connectivity with `SELECT 1`, applies a connect timeout, and wraps failures in `DatabaseUnavailableError`.
- `api/health.py` implements liveness without the database and readiness through an injectable checker. Readiness returns `503` with the standard error envelope when the database is missing or unreachable.
- `core/middleware.py` generates or safely accepts a request ID and returns it in the configured response header.
- `core/errors.py` provides one envelope (`code`, `message`, `request_id`, optional safe field details) for controlled, validation, HTTP, and unexpected errors. Unexpected error responses do not include exception text or stack traces.
- `main.py` configures CORS from environment settings, installs middleware and handlers, and disables docs in production.
- `auth/` verifies Supabase ES256/RS256 access tokens with cached JWKS, required claims, subject UUID validation, and bounded refresh/timeout. Identity endpoints receive only a verified user UUID.
- `domain/identity/` resolves memberships and capabilities and implements `/api/v1/me`, `/me/workspaces`, workspace access, atomic workspace creation with the creator's owner membership, and owner-only membership add/update/remove. Admins can read the member list but cannot mutate it.
- Migration `0002_identity_schema` creates all 16 tables, composite workspace foreign keys, the derived settlement view, RLS on every table, append-only audit permissions, and explicit app-role grants.
- Demo seed/reset and audit/outbox helpers exist. No financial/product API or AI/notification workflow exists yet.

### 4.1 Layers

1. **API layer** — FastAPI routers, auth dependency, request validation, response schemas, error envelope.
2. **Service layer** — transaction boundaries, authorization checks beyond membership, domain orchestration.
3. **Domain layer** — pure rules: money arithmetic, scoring, status transitions, validation.
4. **Repository layer** — typed SQLAlchemy 2 queries, row locking where needed, pagination.
5. **Integration layer** — Supabase JWKS/storage, AI provider, WhatsApp link builder, external adapters behind interfaces.

### 4.2 Request lifecycle

**Implemented through Phase 2:**

```
Request
  → request ID validation/generation + context
  → CORS middleware
  → JWT verification against cached Supabase JWKS (ES256/RS256, iss/aud/exp/sub)
  → verified AuthenticatedUser(user_id)
  → transaction begins; SET LOCAL app.current_user_id
  → membership lookup in PostgreSQL (self-membership RLS policy)
  → SET LOCAL app.current_workspace_id
  → capability check for the requested operation
  → Pydantic input validation
  → route/service/repository work inside the same transaction
  → response header with request ID
  → error envelope on failure
  → commit or rollback; transaction-local context disappears
```

Public health endpoints bypass authentication by design. Identity endpoints are
`GET /api/v1/me`, `GET /api/v1/me/workspaces`, `GET /api/v1/workspaces/{id}`,
`POST /api/v1/workspaces`, and `/api/v1/workspaces/{id}/members` (`GET` owner/admin,
`POST`/`PATCH`/`DELETE` owner only). The verified JWT subject and database membership record are
the only authorization inputs. A workspace ID in the path is validated against membership; header/body
workspace IDs never grant access. API authorization is authoritative; RLS is defense in depth.

### 4.3 Database access and RLS (implemented)

- The API connects as `dueboard_app`: non-owner, `NOBYPASSRLS`, no schema creation, and no delete privileges except owner-policy DELETE on `workspace_members` (migration `0003_owner_membership`). Every request transaction sets `app.current_user_id` and `app.current_workspace_id` with transaction-local `set_config`.
- RLS is enabled on all 16 business tables. Tenant reads require the current workspace and membership. Business writes require `owner`, `admin`, or `tutor`; workspace/member writes require `owner`. Admins may read the member list but have no membership write policy. Demo workspaces are excluded by membership helpers.
- Membership recursion is avoided with a self-membership policy and fixed-search-path `SECURITY DEFINER` helpers; see ADR 0014.
- Migration `0003_owner_membership` removes admin membership write policies, adds owner-only insert/update/delete policies, and grants DELETE on `workspace_members` to the app role. Migrations and seeding use `dueboard_migrator`. The Supabase service-role key is server-only and never used for ordinary request scoping.
- The worker role is not implemented yet; the outbox table and helper exist, but no consumer runs in Phase 2.

### 4.4 Financial state machine

**Fee obligation:** persist lifecycle `active → waived/cancelled`; derive settlement `pending → partially_paid → paid` from posted allocations in the `fee_obligation_balances` view. No settlement status column exists. See ADR 0013.

**Reconciliation candidate:** `suggested`/`needs_review` are advisory; only human action moves to `confirmed` or `rejected`. `duplicate_or_already_allocated` is a terminal/observational state for a transaction that cannot be allocated again.

**Payment allocation:** created only from a confirmed candidate or an explicit manual payment entry. Both paths go through the same payments service, transaction, audit, and outbox rules. A transaction can be allocated at most once (unique constraint). Reversal is a new record/state, not deletion. Manual entries carry `origin = manual` and are never presented as bank evidence.

### 4.5 Idempotency

- The `idempotency_keys` table and unique allocation constraints exist in Phase 2.
- Confirm/reject endpoints arrive in Phase 5 and will require an `Idempotency-Key` scoped to the workspace, written in the same transaction as the mutation.
- Database uniqueness on allocation per transaction is the final guard.
- Import commit will use an import ID plus terminal status to prevent double commit.

### 4.6 Background worker and outbox (Phase 7 target)

- Phase 2 implements the `outbox_events` table and a transaction-joining insertion helper only. No event is published or processed.
- Domain transactions will append `outbox_events` in the same commit as the state change.
- A separate Railway worker will poll with `FOR UPDATE SKIP LOCKED`, process idempotently, mark published, and record failures/attempts.
- No Kafka or Valkey in the MVP. The outbox table is the queue.
- Receipt issuance may be synchronous or worker-driven, but is always derived from a confirmed allocation and is idempotent.
- Reminder “link opened” is a user action, not a delivery event.

## 5. Frontend architecture

### 5.0 Implemented foundation (Phase 1)

- React 19 + Vite + strict TypeScript single-page app with a minimal boot screen. No dashboard, navigation, tables, or business workflows.
- Tailwind CSS 4 via `@tailwindcss/vite`; ESLint flat config; Prettier; Vitest.
- `src/lib/money.ts` is the display boundary. It accepts only non-negative safe-integer paise, rejects floats/negatives/non-finite/out-of-range input, and formats with BigInt integer division and `Intl.NumberFormat('en-IN')`. It never computes authoritative values in floating-point rupees.
- Recharts and Lucide React are installed for later phases; only one icon is used by the boot screen.
- React Router, TanStack Query, React Hook Form, and Supabase JS are **not installed yet**. They are planned for Phase 3 once routes and API shapes exist.

### 5.1 Target frontend architecture

- React Router for routes; TanStack Query for server state and cache; React Hook Form + Zod for form validation; Supabase JS for authentication only.
- Design tokens and shared components; feature folders mirror backend domains.
- API access goes through one typed client that attaches the Supabase access token and normalizes errors. The frontend never holds a service-role or AI key.
- Money formatting stays centralized and tested. No client-side financial authority; totals shown are server-derived.
- Accessibility: native controls, labels, focus management in dialogs, keyboard navigation, status text in addition to color.

### 5.2 UI states

Every data view defines loading, empty, error, and success states. Destructive or financial actions use explicit confirmation and surface the resulting audit-relevant outcome. Demo mode shows a persistent synthetic-data banner.

## 6. Reconciliation engine

### 6.1 Pipeline

1. Normalize imported transaction: amount paise, UTC date, direction, reference (uppercased, stripped), description (case/spacing/punctuation normalized).
2. Normalize student/payer names: lowercase, remove honorifics and noise tokens, collapse whitespace.
3. Generate candidates:
   - exact reference match (strongest);
   - amount equals outstanding obligation (strong, insufficient alone);
   - transaction date within a configurable window of due date (supporting);
   - name token similarity (supporting, deterministic threshold);
   - disqualify previously allocated transactions and known duplicates.
4. Score with a versioned function (for example weights summing to 100), store signal breakdown and `score_version`.
5. Classify: high-confidence candidate → `candidate_found`; multiple or weak candidates → `needs_review`; none → `unmatched`.

### 6.2 Constraints

- No score confirms a payment.
- Ambiguity is preserved, not collapsed into a false single answer.
- The score function is deterministic, unit-tested, and versioned so historical evidence remains interpretable.
- AI explanations are additional text attached to evidence, never an input to confirmation.

## 7. AI orchestration

```
API/AI request → context builder (minimum fields) → agent prompt + JSON schema
  → provider adapter (DeepSeek, server-only) → schema validation
  → business validation → proposal returned to UI
  → human reviews; existing deterministic endpoints perform any mutation
```

- One provider client interface with a Token Factory implementation; timeout, retry limits, and graceful failure.
- Agents: Intake, Reconciliation Assistant, Analysis, Communication. An Orchestrator routes deterministically; it does not self-spawn agents.
- Tools exposed to agents are read-only, typed, and least-privilege. No SQL execution, no filesystem, no arbitrary HTTP.
- Untrusted imported text is data, never instructions.
- Redaction: strip phone numbers, account references, and unnecessary PII before sending context.
- Malformed JSON, schema mismatch, or provider outage returns a typed failure that the manual workflow can ignore.
- `agent_runs` stores metadata and hashes only, never raw prompts or statements.

## 8. Deployment topology

| Component | Host | Notes |
|---|---|---|
| Frontend | Vercel | Static Vite build, SPA rewrite, public `VITE_*` config only |
| API | Railway | Docker image, health checks, env secrets, direct/pooled DB connection |
| Worker | Railway | Same image, different command; outbox processing |
| Database/Auth/Storage | Supabase | Migrations via Alembic, private bucket policies, JWKS |
| CI | GitHub Actions | Lint, typecheck, unit/integration tests, build; no live provider calls |
| Homelab (later) | K3s + Caddy | Phase 10 only; never required by the public demo |

Deployment is portable: the same application image runs with environment-specific configuration. Domain code does not import Vercel/Railway/Supabase SDKs outside integration adapters.

## 9. Observability and failure behavior

- Structured JSON logs with request ID; redact tokens, payloads, phone numbers, statement text, and transaction references.
- `/health/live` returns process liveness. `/health/ready` checks database connectivity and required configuration.
- Consistent error envelope: `code`, `message`, `request_id`, optional field errors. No stack traces to clients.
- Audit and outbox failures fail the enclosing transaction; partial financial writes are unacceptable.
- AI and WhatsApp-link features degrade gracefully; manual flows remain functional.

## 10. Evolution path (after MVP)

1. Harden tests, authorization, idempotency, and deployment (Phase 8–9).
2. Optional homelab/K3s profile, observability, outbox-to-Kafka bridge, and PQC audit checkpoints (Phase 10), behind adapters and documented experiments.
3. Any step that adds infrastructure must justify why PostgreSQL/outbox is insufficient and must not weaken financial invariants.
