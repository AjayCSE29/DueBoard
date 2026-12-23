# DueBoard — Architecture

**Version:** 0.1 (Phase 0 plan)
**Status:** Target architecture. Nothing described here is implemented until the corresponding roadmap phase is marked complete. See [`ROADMAP.md`](ROADMAP.md).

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

## 3. Repository structure (target)

```
DueBoard/
  frontend/
    src/
      app/            router, providers, layouts
      components/     design-system and shared UI
      features/       students, fees, reconciliation, imports, reminders, reports, settings
      lib/            api client, auth, formatting, validation
    tests/
  backend/
    app/
      api/v1/         routers only; no business logic
      core/           config, security, logging, errors, db session
      domain/         identity, students, fees, payments, imports, reconciliation,
                      notifications, reporting, audit, ai
      services/       orchestration across repositories and domain rules
      repositories/   typed SQLAlchemy persistence
      integrations/   supabase, ai provider, storage, messaging link builder
      worker/         outbox consumer entrypoint
      db/             models, migrations (Alembic), RLS policies
    tests/
  docs/
  infra/
    docker/
  .github/workflows/
```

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

### 4.1 Layers

1. **API layer** — FastAPI routers, auth dependency, request validation, response schemas, error envelope.
2. **Service layer** — transaction boundaries, authorization checks beyond membership, domain orchestration.
3. **Domain layer** — pure rules: money arithmetic, scoring, status transitions, validation.
4. **Repository layer** — typed SQLAlchemy 2 queries, row locking where needed, pagination.
5. **Integration layer** — Supabase JWKS/storage, AI provider, WhatsApp link builder, external adapters behind interfaces.

### 4.2 Request lifecycle

```
Request
  → request ID + structured logging
  → JWT verification (JWKS cache, iss/aud/exp/alg allow-list)
  → user identity (sub)
  → workspace membership lookup (DB)
  → role/capability check
  → Pydantic input validation
  → service transaction (SET LOCAL app.current_user_id, app.current_workspace_id)
  → repository/domain work
  → audit/outbox append where required
  → Pydantic response
  → error envelope on failure
```

The verified JWT and membership record are the only authorization inputs. A workspace ID in the path is validated against membership; a workspace ID in a body/header is ignored for authorization. API authorization is authoritative; RLS is defense in depth.

### 4.3 Database access and RLS

- The API connects as `dueboard_app`: `NOBYPASSRLS`. Every request transaction sets `app.current_user_id` and `app.current_workspace_id` with `SET LOCAL`.
- RLS policies allow rows only when `workspace_id` matches `app.current_workspace_id` and the user is a member. Policies are tested directly with a non-bypass role.
- Migrations and seeding use a separate `dueboard_migrator` role. The Supabase service-role key is server-only and never used for ordinary request scoping.
- The worker uses a dedicated role with narrowly scoped access to outbox and the tables it must process.

### 4.4 Financial state machine

**Fee obligation:** `pending → partially_paid → paid`, with `waived`/`cancelled` terminal paths. Transitions are derived from confirmed allocation totals, never set directly by a client.

**Reconciliation candidate:** `suggested`/`needs_review` are advisory; only human action moves to `confirmed` or `rejected`. `duplicate_or_already_allocated` is a terminal/observational state for a transaction that cannot be allocated again.

**Payment allocation:** created only from a confirmed candidate or an explicit manual payment entry. Both paths go through the same payments service, transaction, audit, and outbox rules. A transaction can be allocated at most once (unique constraint). Reversal is a new record/state, not deletion. Manual entries carry `origin = manual` and are never presented as bank evidence.

### 4.5 Idempotency

- Confirm/reject endpoints require an `Idempotency-Key` header (or an equivalent unique request token) scoped to workspace.
- The idempotency record is written in the same transaction as the mutation. A repeat returns the stored outcome.
- Database uniqueness on allocation per transaction is the final guard against races.
- Import commit uses an import ID plus terminal status to prevent double commit.

### 4.6 Background worker and outbox

- Domain transactions append `outbox_events` in the same commit as the state change.
- A separate Railway worker polls with `FOR UPDATE SKIP LOCKED`, processes idempotently, marks published, and records failures/attempts.
- No Kafka or Valkey in the MVP. The outbox table is the queue.
- Receipt issuance may be synchronous or worker-driven, but is always derived from a confirmed allocation and is idempotent.
- Reminder “link opened” is a user action, not a delivery event.

## 5. Frontend architecture

- React 19 + Vite + strict TypeScript single-page app.
- React Router for routes; TanStack Query for server state and cache; React Hook Form + Zod for form validation; Supabase JS for authentication only.
- Tailwind CSS 4 via `@tailwindcss/vite`; design tokens in CSS custom properties.
- Recharts for charts; Lucide React for icons.
- Feature folders mirror backend domains. Shared components live in `components/`, not duplicated per feature.
- API access goes through one typed client that attaches the Supabase access token and normalizes errors. The frontend never holds a service-role or AI key.
- Money formatting is centralized and tested. No client-side financial authority; totals shown are server-derived.
- Accessibility: native controls, labels, focus management in dialogs, keyboard navigation, status text in addition to color.

### 5.1 UI states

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
