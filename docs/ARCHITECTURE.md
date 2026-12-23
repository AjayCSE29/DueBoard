# DueBoard — Architecture

**Version:** 1.1 (Phase 4H)
**Status:** Phase 3 shell/demo mode remains in progress and isolated. Phase 4A adds the workspace-scoped student management domain and API; Phase 4B integrates the Students screen with that API through the existing shell, React Query, Zod contracts, role-aware controls, dialogs and toast patterns; Phase 4C adds the workspace-scoped recurring fee-structure management API; Phase 4D records the accepted period contract; Phase 4E adds user-triggered current-plus-next obligation materialization with overlap and reactivation safeguards; Phase 4F adds read-only obligation list/detail APIs over the PostgreSQL settlement view and hardens activation timestamp/partial-period reporting; Phase 4G adds explicit obligation waiver/cancellation with row locking, allocation restrictions, and append-only audit; Phase 4H adds idempotent manual payment recording with obligation locking, audit, and outbox. Allocation reversals, statement imports, historical backfill, reconciliation, reports and AI remain later milestones. See [`ROADMAP.md`](ROADMAP.md).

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

Implemented through Phase 3:

```
DueBoard/
  frontend/
    src/
      app/             providers, router, protected shell, workspace context
      components/      design system, navigation, tables, dialogs, states
      features/        auth, workspaces, overview, product-screen shells, settings
      lib/             typed API client, env validation, money, roles, statuses
      main.tsx
    e2e/               Playwright browser tests
    playwright.config.ts
    eslint.config.js
    vite.config.ts
  backend/
    app/
      api/
        health.py      /health/live and /health/ready
        v1/identity.py me, memberships, workspace access/creation
        v1/students.py workspace-scoped student management
        v1/fee_structures.py workspace-scoped recurring fee structures and materialization
        v1/fee_obligations.py obligation ledger reads plus waiver/cancel lifecycle
        v1/payments.py     idempotent manual payment recording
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
        students/      student model and service
        fees/          fee-structure and obligation models, period calculator, materialization, ledger queries, lifecycle transitions
        imports/       statement imports and imported transactions
        reconciliation/ candidates
        payments/      allocations, receipts, and manual payment service
        notifications/ reminders and reminder obligations
        audit/         append-only event model + helper
        outbox/        outbox model + helper
        ai/            agent-run metadata model
        idempotency/   idempotency key model and workspace-scoped helpers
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
```

Payments, statement parsing, reconciliation, reminder, report, and AI **APIs do not exist yet**;
their tables exist to lock constraints and isolation before workflows are implemented. Phase 3
renders honest backend-pending states for those areas. Phase 4C implements recurring
fee-structure templates. Phase 4E adds user-triggered materialization of the current and next
complete calendar period. Phase 4F adds read-only obligation list/detail queries over the
security-invoker settlement view, plus activation-sequence/timestamp and partial-period reporting
hardening. Phase 4G adds explicit waiver/cancellation transitions with reason validation, row
locking, posted-allocation restrictions, and append-only audit. Payments, allocation reversals,
and historical backfill remain later milestones.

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
- `domain/students/` implements the workspace-scoped student service: filtered/paginated listing, get, create, partial update, archive and restore. Mutations require `MANAGE_STUDENTS`; reads require `VIEW_WORKSPACE`. Every successful mutation appends an audit event in the same transaction with field-name metadata only. Archive/restore lock the student row with `SELECT ... FOR UPDATE` before checking lifecycle state, so concurrent duplicates serialize to one transition and one audit event. Pagination rejects offsets outside PostgreSQL's representable range.
- Migration `0002_identity_schema` creates all 16 tables, composite workspace foreign keys, the derived settlement view, RLS on every table, append-only audit permissions, and explicit app-role grants.
- Migration `0004_demo_authorization` adds the ADR 0019 database boundary: immutable `demo.v1` template, demo session/rate tables, four dedicated roles, fixed-search-path `SECURITY DEFINER` functions, demo-only RLS policies, and explicit grants. Migration `0005_demo_session_hardening` adds database-enforced rate ceilings and removes caller-supplied cleanup time. Phase 3B adds the demo session API and a bounded cleanup CLI; Phase 3C adds the isolated frontend demo mode. `DEMO_ENABLED` and `VITE_DEMO_ENTRY_ENABLED` default to false, so no demo path is exposed in normal configuration.
- Phase 4A adds the student management API. Phase 4C adds the recurring fee-structure management API: filtered/paginated listing, get, create, partial update, activate and deactivate. Phase 4E adds `POST /api/v1/workspaces/{id}/fee-structures/{fee_structure_id}/materialize`, which generates eligible current-plus-next obligations. Phase 4F adds read-only `GET /api/v1/workspaces/{id}/fee-obligations` and `GET /{obligation_id}` over `fee_obligation_balances` plus student name/status. Phase 4G adds `POST /fee-obligations/{obligation_id}/waive` and `/cancel`, with reason validation, obligation-row locking, posted-allocation restrictions, and same-transaction audit. Phase 4H adds `POST /api/v1/workspaces/{id}/payments/manual`, creating one manual transaction and one posted allocation under an obligation lock, idempotency, audit, and outbox. Statement imports, reconciliation, receipts, reminders, reports and AI APIs do not exist yet.
- `domain/fees/` separates the recurring template (`fee_structures`) from individual obligations (`fee_obligations`). Fee-structure mutations require `MANAGE_FEES`, lock the row before update/transition, validate the resulting complete structure, and append exactly one same-transaction audit event per real change. Materialization locks the same parent row, uses a pure `calendar-v1` period calculator, derives the workspace-local current date, skips partial/inactive/custom structures, applies the latest `fee_structure.activated` audit timestamp as the reactivation boundary, reports exact-existing and non-identical overlapping periods without modification, inserts only new periods with database conflict handling, snapshots integer paise, and audits only inserted obligations. Existing obligations are never rewritten or revived; settlement remains derived. `custom` remains an explicitly managed recurrence placeholder.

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
`POST /api/v1/workspaces`, `/api/v1/workspaces/{id}/members` (`GET` owner/admin,
`POST`/`PATCH`/`DELETE` owner only), `/api/v1/workspaces/{id}/students`
(`GET`/`POST`, `GET`/`PATCH /{student_id}`, `POST /{student_id}/archive`, `POST /{student_id}/restore`),
`/api/v1/workspaces/{id}/fee-structures` (`GET`/`POST`, `GET`/`PATCH /{fee_structure_id}`,
`POST /{fee_structure_id}/activate`, `POST /{fee_structure_id}/deactivate`,
`POST /{fee_structure_id}/materialize`), and
`/api/v1/workspaces/{id}/fee-obligations` (`GET`, `GET /{obligation_id}`,
`POST /{obligation_id}/waive`, `POST /{obligation_id}/cancel`).
Student reads require `VIEW_WORKSPACE`; student writes require `MANAGE_STUDENTS` (owner/admin/tutor).
Fee-structure reads require `VIEW_WORKSPACE`; writes and materialization require `MANAGE_FEES` (owner/admin/tutor).
Obligation reads require `VIEW_WORKSPACE`, so all four roles can read. Waiver/cancellation require `MANAGE_FEES` (owner/admin/tutor); viewer is read-only.
The verified JWT subject and database membership record are the only authorization inputs. A workspace
ID in the path is validated against membership; header/body workspace IDs never grant access. API
authorization is authoritative; RLS is defense in depth.

### 4.3 Database access and RLS (implemented)

- The API connects as `dueboard_app`: non-owner, `NOBYPASSRLS`, no schema creation, and no delete privileges except owner-policy DELETE on `workspace_members` (migration `0003_owner_membership`). Every request transaction sets `app.current_user_id` and `app.current_workspace_id` with transaction-local `set_config`.
- RLS is enabled on all 16 business tables and the three demo authorization tables. Tenant reads require the current workspace and membership. Business writes require `owner`, `admin`, or `tutor`; workspace/member writes require `owner`. Admins may read the member list but have no membership write policy. Demo workspaces are excluded by membership helpers.
- Membership recursion is avoided with a self-membership policy and fixed-search-path `SECURITY DEFINER` helpers; see ADR 0014.
- Migration `0003_owner_membership` removes admin membership write policies, adds owner-only insert/update/delete policies, and grants DELETE on `workspace_members` to the app role. Migrations and seeding use `dueboard_migrator`. The Supabase service-role key is server-only and never used for ordinary request scoping.
- The worker role is not implemented yet; the outbox table and helper exist, but no consumer runs in Phase 2.

**Demo authorization database path (implemented, public demo disabled):**

```
dueboard_app
  -> app.create_demo_session(token_hash, expires_at, ip_hash, seed_version, limits...)
       -> advisory issuance lock and durable per-IP/daily/active checks
       -> app.clone_demo_workspace(seed_version)       [owner: dueboard_demo_provisioner]
       -> app.is_demo_workspace(workspace_id)          [owner: dueboard_migrator]
       -> insert demo_sessions + demo_issuance_events [owner: dueboard_demo_session]

dueboard_app
  -> app.resolve_demo_session / revoke_demo_session / is_active_demo_session

dueboard_demo_cleanup_executor
  -> app.cleanup_demo_sessions                       [owner: dueboard_demo_cleanup]
```

The outer issuance function is the only path that can clone. `dueboard_app` has no EXECUTE on the clone or cleanup functions and no table grants on demo session/template tables. The cleanup executor has no table grants and only cleanup-function EXECUTE. The NOLOGIN owners cannot log in; `dueboard_migrator` holds a `SET`-only, non-inheriting membership used solely to assign function ownership during migrations.

Demo tenant reads require transaction-local `app.current_demo_session_id`, `app.current_demo_workspace_id`, and `app.current_demo_token_hash`. Additive RLS policies call `app.is_active_demo_session`, which verifies the stored token hash, active status, expiry, session/workspace binding, and actual `workspaces.is_demo = true`. Forged, missing, expired, revoked, or cross-workspace context returns no rows. No policy queries `demo_sessions` recursively.

Cloned rows are ordinary tenant rows under a fresh demo workspace, so existing composite foreign keys and constraints remain authoritative. Cleanup deletes only expired/revoked sessions' synthetic workspaces and refuses a session bound to a non-demo workspace.

**Demo session HTTP lifecycle (implemented, disabled by default):**

```
POST   /api/v1/demo/sessions        public issuance (DEMO_ENABLED only)
GET    /api/v1/demo/session         X-Demo-Token active-session status
DELETE /api/v1/demo/session         idempotent X-Demo-Token revocation
POST   /api/v1/demo/session/reset   revoke + issue in one transaction
```

- The raw token is a 256-bit random value returned once. Only its SHA-256 hash is stored; the token is never logged or placed in a URL. The API derives session and workspace IDs from the database, never from the browser.
- Normal Authorization bearer authentication and demo `X-Demo-Token` authentication are mutually exclusive. Normal routes reject the demo header; demo routes reject any Authorization header.
- Issuance resolves the client IP from `request.client.host`. Forwarding headers are ignored unless the immediate peer is in `DEMO_TRUSTED_PROXY_CIDRS`; the chain is parsed from the trusted end and malformed/ambiguous chains fail closed. Only `HMAC-SHA256(ip, DEMO_IP_HASH_SECRET)` is stored.
- Issuance calls the database function inside one transaction and returns the token only after commit. Reset resolves the old session, revokes it, and issues a new session in the same transaction; failure rolls back the revocation. Revocation is idempotent and non-enumerating.
- `DEMO_TOKEN_TTL_SECONDS` is capped at 30 minutes. API limit settings are capped at the database ceilings (900-second window, 5 per IP, 50 active, 500 daily). Stricter limits are allowed; values above the ceilings are rejected by the database.
- The cleanup CLI runs as `dueboard_demo_cleanup_executor` using only `DEMO_CLEANUP_DATABASE_URL`, verifies its role, and calls only `app.cleanup_demo_sessions(batch_size)`. It emits only a sanitized deleted count and does not run on a scheduler.
- The API computes the TTL baseline from PostgreSQL transaction time (`SELECT now()` in the same transaction), not the application clock, so a maximum 30-minute TTL cannot be rejected by clock skew. Successful issuance/reset responses use `Cache-Control: no-store` and `Pragma: no-cache`; `429` responses include a bounded `Retry-After`.

**Frontend normal and demo modes (implemented, demo disabled by default):**

- `VITE_API_BASE_URL` is required in both modes. Normal sign-in additionally requires `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. Demo mode works with no Supabase configuration when `VITE_DEMO_ENTRY_ENABLED=true`; that flag is only a visibility hint and the backend `DEMO_ENABLED` remains authoritative.
- The auth context carries an explicit mode discriminator (`restoring`, `normal`, `demo`). Demo sessions are not represented as normal authenticated users. Normal and demo credentials are mutually exclusive: the API client attaches exactly one of `Authorization: Bearer` or `X-Demo-Token` per request.
- Demo tokens live only in `sessionStorage` under `dueboard.demoToken`; no localStorage, cookie, URL, or query storage is used. Tokens are never logged or placed in application response state. Tokens, IPs, and session/workspace IDs are never exposed in HTTP responses.
- On reload, the frontend reads the token, calls `GET /api/v1/demo/session`, and enters demo mode only after backend confirmation. HTTP 401 clears the token and shows an honest invalid/expired/revoked notice. Transient 429/500/503, network, or invalid-response failures retain the token and show a manual Retry verification action; they never issue a replacement session automatically. A stored token alone is never treated as authentication.
- Before issuance, the token service verifies that `sessionStorage` is accessible and can hold a 64-character token; if not, it fails before calling the backend. If storage still fails after issuance, it attempts revocation with the new token before returning a safe error. Entry issues a session through the real API. Reset replaces the token only after a successful response. Exit always clears local storage even if server-side revocation cannot be confirmed, and reports that honestly.
- The existing shell and routes are reused. Demo mode uses a synthetic workspace adapter (no normal workspace queries), a persistent `Synthetic demo — not real data` banner with expiry/reset/exit, and backend-pending states for Overview, Students, Fee Ledger, Reconciliation, Reminders, and Reports. Settings shows a demo-safe notice instead of member administration.

### 4.4 Financial state machine

**Fee structure:** a recurring template with `is_active` lifecycle. Create defaults to active; activate/deactivate are idempotent and audit only actual transitions. Editing or deactivating a structure never rewrites previously materialized obligations.

**Fee obligation materialization:** user-triggered generation considers the workspace-local current calendar period plus the next. Monthly uses calendar months; quarterly uses calendar quarters; only complete periods inside `[start_date, end_date]` are eligible; no proration. Due dates use `due_day` in the period's first month. Custom structures are skipped. Partial periods are returned with explicit `partial_start`/`partial_end`/`partial_start_and_end` reasons and are never inserted or audited. The latest `fee_structure.activated` audit event ordered by append-only `sequence`, converted to workspace time, is the reactivation boundary; new activation events capture `clock_timestamp()` after the fee-structure row lock so a lock wait across local midnight cannot corrupt the boundary. Inactive gaps are not automatically backfilled. Exact-existing periods are reported; non-identical overlaps for the same structure are reported and never inserted, split, or rewritten. The structured partial unique index plus `ON CONFLICT DO NOTHING` makes retries/concurrency safe. Each newly inserted obligation snapshots the structure amount, uses lifecycle `active`, and appends one same-transaction audit event.

**Fee obligation read model:** list/detail queries read `fee_obligation_balances` (security-invoker view) joined to students for name/status. Settlement values and settlement-status filters come only from the view; Python does not recalculate them. The API exposes no student contact/guardian/notes fields. Archived students remain visible by default; pagination is bounded and ordered by due date, period start, and obligation ID.

**Fee obligation lifecycle:** explicit `active → waived` and `active → cancelled` actions require `MANAGE_FEES`, a trimmed reason (max 1000), and a `SELECT ... FOR UPDATE` lock on the obligation row before checking lifecycle or allocations. Waiver persists `waived_reason`; cancellation keeps its reason in append-only audit. Fully paid obligations cannot be waived; any posted allocation blocks cancellation; reversed allocations do not count. `waived`/`cancelled` are terminal for this milestone, opposite actions return 409, repeated same actions are no-ops, and no reactivation route exists. Successful transitions append one audit event in the same transaction; audit failure rolls back the lifecycle update. Future payment-allocation posting must lock the same obligation row and re-check lifecycle state before inserting.

**Fee obligation:** persist lifecycle `active → waived/cancelled`; derive settlement `pending → partially_paid → paid` from posted allocations in the `fee_obligation_balances` view. No settlement status column exists. See ADR 0013.

**Reconciliation candidate:** `suggested`/`needs_review` are advisory; only human action moves to `confirmed` or `rejected`. `duplicate_or_already_allocated` is a terminal/observational state for a transaction that cannot be allocated again.

**Payment allocation:** created only from a confirmed candidate or an explicit manual payment entry. Both paths go through the same payments service, transaction, audit, and outbox rules. A transaction can be allocated at most once (unique constraint). Reversal is a new record/state, not deletion. Manual entries carry `origin = manual` and are never presented as bank evidence.

**Manual payment:** `POST /payments/manual` requires `MANAGE_FEES` and an `Idempotency-Key`. The service acquires a workspace/key advisory lock, replays or conflicts an existing idempotency record, locks the obligation row, reads `outstanding_paise` from `fee_obligation_balances`, rejects non-active/fully-paid/over-allocations, then inserts one manual `ImportedTransaction` and one posted `PaymentAllocation` with the full amount, DB `clock_timestamp()` confirmation, and the allocation idempotency key. One audit and one outbox event commit in the same transaction; audit/outbox/idempotency failure rolls everything back. No `StatementImport`, bank fingerprint, or settlement column is created; the response identifies `origin = manual` and `allocation_status = posted`.

### 4.5 Idempotency

- The `idempotency_keys` table and unique allocation constraints exist in Phase 2.
- Phase 4H manual payments require an `Idempotency-Key` (8–128 chars) scoped to the workspace, written in the same transaction as the payment. A workspace/key advisory lock serializes same-key requests; same endpoint/hash replays the stored response, changed payload/endpoint returns 409, and expired rows are never recycled into a new financial event.
- Confirm/reject endpoints arrive in Phase 5 and will require an `Idempotency-Key` scoped to the workspace, written in the same transaction as the mutation.
- Database uniqueness on allocation per transaction and the partial unique `(workspace_id, idempotency_key)` allocation index are final guards.
- Materialization uses the structured partial unique index on `(workspace_id, student_id, fee_structure_id, period_start, period_end)` plus `ON CONFLICT DO NOTHING`; the fee-structure row lock serializes edits and materialization for the same template.
- Import commit will use an import ID plus terminal status to prevent double commit.

### 4.6 Background worker and outbox (Phase 7 target)

- Phase 2 implements the `outbox_events` table and a transaction-joining insertion helper only. No event is published or processed.
- Domain transactions append `outbox_events` in the same commit as the state change; Phase 4H manual payments enqueue one `payment.manual_recorded` event atomically with the transaction, allocation, audit, and idempotency response.
- A separate Railway worker will poll with `FOR UPDATE SKIP LOCKED`, process idempotently, mark published, and record failures/attempts.
- No Kafka or Valkey in the MVP. The outbox table is the queue.
- Receipt issuance may be synchronous or worker-driven, but is always derived from a confirmed allocation and is idempotent.
- Reminder “link opened” is a user action, not a delivery event.

## 5. Frontend architecture

### 5.0 Implemented foundation (Phase 3–4E)

- React 19 + Vite + strict TypeScript single-page app. React Router 7 handles `/sign-in`, `/overview`, `/students`, `/fee-ledger`, `/reconciliation`, `/reminders`, `/reports`, `/settings`, `/` redirect and not-found routes.
- Desktop shell: sidebar with workspace selector, exact seven destinations, account menu. Mobile shell: top workspace selector, four bottom destinations, and an accessible More dialog containing Fee Ledger, Reminders, Reports, Settings and account/sign-out.
- TanStack Query holds server state; React Hook Form + Zod power sign-in, workspace creation, and member addition. Supabase JS handles authentication only.
- `src/lib/env.ts` validates public Vite configuration at startup. Missing/invalid configuration shows a configuration-required screen and never fabricates a session.
- `src/lib/api-client.ts` attaches the current Supabase Bearer token, validates responses with Zod, normalizes backend errors (401/403/404/422/503, malformed response, network/timeout), and handles session expiry by signing out.
- Workspace context stores a selected ID as a convenience only, validates it against `/me/workspaces`, and always takes the role from backend data. No role is accepted from a URL/body.
- Role-aware settings use the real Phase 2 endpoints: owner-only add/update/remove; owner/admin member-list visibility; tutor/viewer restricted. The add-member form states that it requires an existing user UUID and does not send invitations.
- Shared components: buttons, inputs, selects, labels, fields, tables, status badges, dialogs, toasts, skeletons, empty/error/pending states, page headers, workspace selector.
- `src/lib/money.ts` remains the only paise formatter. Status labels remain textual, not color-only.
- Overview shows live workspace identity only; no financial totals. Fee ledger, reconciliation, reminders and reports remain backend-pending shells. Students is now connected to the real workspace-scoped API.
- The seeded demo workspace is intentionally not exposed to normal membership. Phase 3C adds a separate frontend demo mode only when both the frontend visibility hint and the backend demo are enabled; otherwise the sign-in screen states that demo entry is disabled.
- Phase 4B adds `features/students/` contracts and React Query hooks for list/search/status/pagination, detail, create, partial update, archive and restore. Query keys include workspace and filter state, mutations invalidate only the current workspace's lists, and the page consumes the existing `useWorkspace`/`useAuth` contexts. Viewer roles are read-only; owner/admin/tutor controls call the real API.
- Student UI uses search-on-submit (no per-keystroke requests), bounded page size 25, active/archived/all filters, explicit loading/empty/error/retry states, profile/details/edit/archive-confirmation/restore flows, and no invented financial data. Demo mode renders an honest unavailable notice and issues no student API requests.
- Playwright verifies shell/navigation/workspace/role and student flows at 360, 390 and desktop, including overflow checks, dialogs, keyboard Escape, real request parameters and workspace isolation. Evidence: `docs/evidence/phase3/` and `docs/evidence/phase4b/`.

### 5.1 Remaining frontend work

- Wire fee ledger, reconciliation, reminders and reports to real endpoints as they are implemented. The fee-structure template and materialization APIs exist, but obligation listing/lifecycle actions and the Fee Ledger UI remain pending.
- Complete demo security review and later-phase cleanup/business-data work before enabling public demo entry.
- Add workspace settings editing when an update endpoint exists.
- Add route-level code splitting if the >500 kB bundle warning becomes a measured problem.
- Run live Supabase browser auth verification when project credentials exist.

### 5.2 UI states

Every implemented data view defines loading, empty, error, and success states. Financial screens state that their backend API is pending. Destructive membership actions use explicit confirmation; reminder delivery is never implied. Demo entry remains an honest unavailable state until the backend boundary exists.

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
