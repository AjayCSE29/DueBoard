# DueBoard — Roadmap

**Version:** 1.0
**Last updated:** 23 December 2026
**Rule:** Status changes only after the acceptance criteria are met by working code and observed checks. A feature is not “done” because it is planned or scaffolded.

## Status summary

| Phase | Name | Status | Depends on |
|---|---|---|---|
| 0 | Re-scaffold the project plan | **Complete** (documentation) | — |
| 1 | Engineering foundation | **Complete** | Phase 0 |
| 2 | Database and identity | **Complete** — live Supabase verification still unverified | Phase 1 |
| 3 | Frontend | In progress — shell/auth/routes/workspace flows verified; demo blocked; financial APIs pending | Phase 1, Phase 2 API |
| 4 | Core financial operations | In progress — students, fee structures, materialization, obligation ledger, lifecycle actions, and manual payments implemented; allocation reversals/backfill pending | Phase 2, Phase 3 shell |
| 5 | Reconciliation | Not started | Phase 4 |
| 6 | AI | Not started | Phase 5, provider credentials |
| 7 | Notifications and reports | Not started | Phase 4, Phase 5 |
| 8 | Reliability and security | Not started | Phases 4–7 |
| 9 | Production deployment | Not started | Phase 8 |
| 10 | Homelab and portfolio extension | Not started | Phase 9 |

No phase may be skipped. Do not start Phase 10 while any P0 (Phases 1–9) criterion is failing.

## Phase 0 — Re-scaffold the project plan

**Status:** Complete.
**Goal:** Establish truth, scope, architecture, security expectations, and a dependency-aware plan before code.

### Deliverables

- `AGENTS.md` — permanent engineering contract.
- `README.md` — product and architecture overview.
- `docs/PRODUCT_SPEC.md` — problems, users, journeys, requirements.
- `docs/ARCHITECTURE.md` — modular monolith, boundaries, data flow.
- `docs/DATA_MODEL.md` — entities, constraints, invariants.
- `docs/SECURITY.md` — threat model and controls.
- `docs/DEVELOPMENT.md` — reproducible environment plan.
- `docs/TESTING.md` — strategy and required matrices.
- `docs/DECISIONS/` — ADRs for costly-to-reverse choices.
- Verified repository identity and provider compatibility.

### Verification performed

- Confirmed `AjayCSE29/DueBoard` is public, empty, default branch `main`, no local commits.
- Confirmed Git remote identity and GitHub CLI authentication.
- Confirmed Node 24.22.3, npm 11.19.1, Python 3.14.10 with uv 0.13.10, Docker 29.10.1, PostgreSQL client 16.15.
- Confirmed the Token Factory `/v1/models` endpoint exposes `deepseek-v4.1-flash-1214`.
- Confirmed a Chat Completions JSON-mode request to `deepseek-v4.1-flash-1214` succeeds.
- No application features were implemented in this phase.

### Phase 0 exit criteria

- Documentation exists and describes the intended implementation truthfully. **Met.**
- Open uncertainties are recorded rather than assumed. **Met.**
- Phase 1 has explicit acceptance criteria. **Met below.**

## Phase 1 — Engineering foundation

**Status:** Complete.
**Goal:** A reproducible skeleton that builds, lints, type-checks, tests, and runs with no fake feature logic.

### Work

- Create `frontend/` (React 19, Vite, TS strict, Tailwind 4 via `@tailwindcss/vite`, ESLint, Prettier, Vitest) and `backend/` (Python 3.13 via uv, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Ruff, mypy strict, pytest).
- Add `docker-compose` for local PostgreSQL 16 with migrator/app roles.
- Add `.github/workflows/ci.yml` running real checks.
- Add `/health/live` and `/health/ready` (readiness checks database connectivity).
- Add typed configuration loading with startup validation and redacted errors.
- Add the shared error envelope and request ID middleware.
- Add `scripts/check.sh` as the single verification entry point.
- Add initial ADRs for mypy, frontend state/router choices, and any dependency added.

### Acceptance criteria

1. `npm ci && npm run build` succeeds from a clean checkout.
2. `uv sync --python 3.13` succeeds from lockfiles; the API starts.
3. Ruff format check, Ruff lint, and mypy strict pass.
4. `pytest` passes, including a test proving `/health/live` works without DB and `/health/ready` fails cleanly when DB is unreachable.
5. Vitest runs at least one meaningful test (e.g. money formatter) and passes.
6. CI is green on `main`; it does not call live AI or production Supabase.
7. The migration baseline applies to an empty PostgreSQL database.
8. No secrets are committed; `.env` remains ignored; `.env.example` stays placeholder-only.
9. README/DEVELOPMENT commands match reality.

### Local verification (Phase 1)

- Frontend: `npm ci`, Prettier check, ESLint, TypeScript, 11 Vitest tests, and production build passed.
- Backend: Python 3.13.18 via uv, frozen sync, Ruff format/lint, strict mypy, and 17 pytest tests passed.
- PostgreSQL 16.16 started with the committed roles/init configuration; app and migrator roles connected; app role is `NOBYPASSRLS`.
- Alembic `0001_baseline` upgrade, downgrade to base, and re-upgrade succeeded.
- `/health/live` passed without a database; `/health/ready` returned 200 with PostgreSQL and 503 when configured to an unreachable database, with no credential leakage.
- CI passed on the `phase-1/engineering-foundation` push and pull request with current action majors: [run 51292173523](https://github.com/AjayCSE29/DueBoard/actions/runs/51292173523).

## Phase 2 — Database and identity

**Status:** Complete locally and in CI, including the post-merge owner-only membership authorization correction (`0003_owner_membership`). Live Supabase JWKS verification remains an explicit limitation.
**Goal:** Workspace-scoped, authenticated, tenant-isolated persistence.

### Work completed

- `0002_identity_schema` migration: all 16 tables, composite workspace foreign keys, constraints, partial indexes, derived `fee_obligation_balances` view, RLS on every table, append-only audit privileges, and explicit app grants.
- Separate `dueboard_migrator` (schema owner) and `dueboard_app` (non-owner, `NOBYPASSRLS`, no delete/schema creation) roles.
- PyJWT + `cryptography` JWKS verifier for ES256/RS256 with issuer/audience/expiry/`nbf`/subject checks, bounded cache/timeout, rotation handling, and no service-role auth path.
- Identity endpoints: `GET /me`, `GET /me/workspaces`, `GET /workspaces/{id}`, `POST /workspaces`, and owner/admin member-list plus owner-only add/update/remove membership routes.
- Membership resolution, corrected role capability matrix (owner-only settings/members), transaction-local `app.current_user_id`/`app.current_workspace_id`, and owner-only membership policies in migration `0003_owner_membership`.
- Deterministic synthetic demo seed/reset (`demo.v1`), hidden from ordinary app-role access.
- Audit and outbox helpers with workspace-context enforcement, sensitive-key rejection, advisory-locked audit sequence, and caller transaction semantics.
- 159 backend tests, including 79 RLS tests as the app role and 23 mocked JWKS security tests.

### Work not completed in Phase 2

- Live Supabase JWKS verification (no configured project).
- Database-level last-owner constraint (service-level guard exists).
- Any financial/product API, worker consumer, or frontend product screen.

### Acceptance criteria

1. Migrations apply cleanly to an empty database and downgrade where practical. **Met locally.**
2. Two workspaces are seeded; API and RLS isolation tests pass for each implemented resource. **Met locally.**
3. Token verification rejects wrong issuer/audience/signature/expiry/algorithm. **Met with mocked JWKS; live Supabase not verified.**
4. A client-provided workspace ID cannot override membership. **Met (API and RLS tests).**
5. Demo data is synthetic and visibly labelled; demo does not touch real workspaces. **Met locally.**
6. RLS is enabled on every workspace-scoped table, verified by introspection. **Met (16/16 tables).**
7. Service-role key is not used for request-scoped authorization. **Met by design and configuration; no service-role credential is present.**
8. Live Supabase JWKS verification. **Not performed; explicit gap.**
9. Owner-only settings and membership mutations at API and RLS levels. **Met locally; admin member read visibility preserved.**

### Verification evidence

- Clean PostgreSQL 16 database: migrations through `0003_owner_membership` upgrade, downgrade to base, and re-upgrade passed; `alembic check` reports no drift.
- 159 backend tests passed locally; 79 RLS tests always use `dueboard_app`.
- Role introspection: app role is non-owner, `rolbypassrls = false`, no schema-create/DELETE/audit-UPDATE/TRUNCATE privileges.
- JWT: 23 tests cover ES256/RS256 and all required negative cases using generated keys and mocked JWKS.
- Base Phase 2 CI passed: [run 51297246688](https://github.com/AjayCSE29/DueBoard/actions/runs/51297246688).
- Authorization-fix CI passed: [run 51299236176](https://github.com/AjayCSE29/DueBoard/actions/runs/51299236176) (push) and [run 51299256795](https://github.com/AjayCSE29/DueBoard/actions/runs/51299256795) (PR). Backend ran migrations through `0003`, drift check, and all 159 tests against PostgreSQL 16.

## Phase 3 — Frontend

**Status:** In progress — shell, authentication, routes, workspace selection/creation, role-aware settings/membership, shared design system, and browser verification are complete. Phase 3A implements the ADR 0019 database/role/RLS layer; Phase 3B adds the disabled-by-default demo session API, proxy/IP handling, authentication separation, and bounded cleanup CLI; Phase 3C adds the isolated frontend demo mode with sessionStorage-only tokens, persistent synthetic banner, and real-backend browser tests. Public demo access remains disabled by default (`DEMO_ENABLED=false`, `VITE_DEMO_ENTRY_ENABLED=false`), and demo business-data APIs, a scheduler, and financial workflows remain unavailable. ADR 0019 remains Proposed pending security review. The complete reconcile → confirm → receipt journey belongs to Phase 5/7/9. The phase is not marked complete.
**Goal:** The design system and navigable application shell, wired to real endpoints as they land.

### Work completed

- React Router, TanStack Query, Supabase JS, React Hook Form + Zod, typed API client, environment validation.
- Exact desktop navigation and four mobile destinations; mobile More dialog.
- Sign-in, auth loading, session-expiry handling, configuration-required state, not-found route.
- Workspace selector, workspace creation, no-workspace state.
- Real workspace identity on Overview; no fabricated financial totals.
- Role-aware settings: owner-only member add/update/remove, admin read-only list, tutor/viewer restriction; add-member flow explicitly accepts an existing user UUID.
- Shared components, dialogs, toasts, skeletons, empty/error/pending states, status badges, responsive table adaptations.
- 57 Vitest tests and 12 Playwright tests at 360, 390 and desktop. Evidence in `docs/evidence/phase3/`.
- Phase 3A database candidate: migration `0004_demo_authorization`, immutable `demo.v1` template, session/rate tables, four dedicated roles, fixed-search-path SECURITY DEFINER functions, additive demo RLS, atomic clone/session issuance, and cleanup. 26 adversarial PostgreSQL tests plus migration cycle evidence. Public demo remains disabled.
- Phase 3B backend lifecycle: migration `0005_demo_session_hardening` with hard rate ceilings and database-time cleanup; `DEMO_ENABLED=false` default; validated demo configuration; 256-bit hash-only tokens; `POST/GET/DELETE /api/v1/demo/session(s)` and atomic reset; `X-Demo-Token` isolation from normal Bearer auth; trusted-proxy/IP HMAC handling; bounded cleanup CLI using only `dueboard_demo_cleanup_executor`.
- Phase 3C frontend demo: independent normal/demo environment validation, explicit auth-mode discriminator, one-credential-per-request API client, sessionStorage-only token store, restore/reset/exit lifecycle, persistent synthetic banner, demo-safe shell/pages, honest 429/503 messages, and Playwright evidence against a real backend/PostgreSQL at 360/390/desktop.

### Work not completed / blocked

- Public demo access: the database boundary, backend session API, cleanup CLI, and frontend demo mode exist, but both enabling flags default false. There is no scheduler, demo business-data API, financial workflow, or public production enablement. No bypass or fabricated success path was created. ADR 0019 remains Proposed pending security review. The full confirmation/receipt journey is owned by Phase 5/7/9.
- Financial Overview totals, students, fee ledger, reconciliation, reminders and reports: backend APIs do not exist yet.
- Workspace settings editing: no update endpoint exists.
- Live Supabase sign-in/browser verification: no project credentials exist; Playwright uses a test-only session and intercepted API.

### Acceptance criteria

1. Navigation works on desktop and mobile; More contains Fee Ledger, Reminders, Reports, Settings. **Met (unit + Playwright).**
2. No horizontal overflow at 360px/390px/desktop on all seven routes. **Met (Playwright).**
3. Money and status formatting are centralized and tested. **Met.**
4. Loading, empty, error, and pending states exist; success states are limited to real workspace/member data. **Met for available data.**
5. Primary flows are keyboard operable with focus/visible focus and dialog Escape. **Met (basic Playwright + component tests).**
6a. Demo authorization and isolated synthetic workspace access are implemented, labelled synthetic, and expose no real tenant data. **Partially met — database/role/RLS, backend session API, cleanup CLI, and frontend demo mode are implemented and tested. Scheduled cleanup, demo business-data APIs, financial workflows, and public enablement are not implemented; both demo flags remain false by default. ADR 0019 remains Proposed.**
6b. The full demo journey (import → reconcile → confirm → balance → receipt) works through real domain services. **Owned by Phase 5/7/9; not a Phase 3 deliverable.**
7. Visual direction follows `AGENTS.md`; no gradients/glassmorphism/generic AI dashboard styling. **Implemented and captured in screenshots; no formal human visual sign-off.**
8. Screens are exercised in a real browser. **Met (12 Playwright tests).**

### Browser evidence

- [`docs/evidence/phase3/README.md`](evidence/phase3/README.md) with desktop overview/students/workspace/admin settings and mobile overview/More/settings/sign-in screenshots.
- No document-level overflow at 360/390/desktop across all routes.
- The Playwright harness uses a test-only Supabase-compatible session and same-origin intercepted identity API; it does not verify live Supabase issuance.
- CI passed on the Phase 3 branch and pull request: [run 51304977948](https://github.com/AjayCSE29/DueBoard/actions/runs/51304977948) (push) and [run 51304988886](https://github.com/AjayCSE29/DueBoard/actions/runs/51304988886) (PR). Frontend ran unit/build/Playwright browser tests; backend remained green through `0003`.
- Phase 3A local evidence: 182 backend tests passed, including 23 adversarial demo database tests; `0004` upgraded, downgraded to `0003`, and re-upgraded with no drift. Fresh PostgreSQL 16 role bootstrap and migrations were also exercised.
- Phase 3B local evidence: 217 backend tests passed, including API, proxy/IP, CLI, and 26 demo database tests; `0005` upgraded, downgraded to `0004`, and re-upgraded with no drift. The demo remains disabled by default.
- Phase 3C local evidence: 219 backend tests, 102 frontend Vitest tests, and 17 Playwright tests passed. Demo Playwright used a real FastAPI/PostgreSQL backend and a demo-only Vite server without Supabase; evidence is in `docs/evidence/phase3c/`. Branch/PR CI evidence is recorded on the pull request after pushing.

### Demo phase ownership

The original “demo works end to end” criterion is split:

| Demo capability | Owner |
|---|---|
| Server-issued demo session, token binding, isolated synthetic workspace, synthetic banner, expiry/revocation, cleanup | Phase 3 closeout (after ADR 0019 security approval) |
| Statement import and reconciliation confirmation/allocation/balance | Phase 5 |
| Receipt derived from confirmed synthetic allocation | Phase 7 |
| Abuse/load/security verification and public enablement | Phase 8/9 |

A Phase 3 authorization/access implementation must not be described as a complete demo. The complete demo remains unavailable until Phase 5/7 APIs exist and are verified.

## Phase 4 — Core financial operations

**Status:** In progress. Phase 4A implements the workspace-scoped student domain and API; Phase 4B integrates the Students screen with the real API; Phase 4C implements the workspace-scoped recurring fee-structure management API. Phase 4D records the approved fee-obligation period semantics and materialization contract in ADR 0020. Phase 4E implements user-triggered materialization of the current and next complete calendar periods, with an overlap safeguard and audit-derived reactivation boundary. Phase 4F adds read-only obligation list/detail APIs backed by the PostgreSQL settlement view, hardens activation timestamp ordering, and reports partial-period skip reasons. Phase 4G adds explicit human waiver/cancellation transitions with reason validation, row locking, allocation restrictions, and append-only audit. Phase 4H adds idempotent manual payment recording with one manual transaction, one posted allocation, row-locked over-allocation checks, audit, and outbox. Allocation reversals, statement imports, historical backfill, totals, reports and the remaining frontend financial workflows remain pending. The phase is not complete.

**Goal:** Students, fees, obligations, payments, balances, and audit — correct and tested.

### Work

- **Phase 4A implemented:** Student list/search/status filters, bounded pagination, get, create, partial update, archive, restore, capability authorization, RLS-backed access, and same-transaction audit events.
- **Phase 4B implemented:** Functional Students page with search/status/pagination, create/edit dialogs, profile details, archive confirmation/restore, role-aware controls, demo-mode isolation, and real API-backed React Query flows.
- **Phase 4C implemented:** Recurring fee-structure list/get/create/partial-update/activate/deactivate API with integer-paise validation, same-workspace student checks, capability authorization, RLS-backed access, row locking for updates/transitions, and same-transaction audit events. Obligation materialization is not implemented.
- **Phase 4D design:** Fee-obligation period semantics and materialization contract recorded in [ADR 0020](DECISIONS/0020-fee-obligation-period-semantics.md), now accepted.
- **Phase 4E implemented:** User-triggered `POST /api/v1/workspaces/{workspace_id}/fee-structures/{fee_structure_id}/materialize` generates the current and next complete calendar periods for monthly/quarterly structures using the authorized workspace timezone. It acquires a parent fee-structure row lock, skips inactive/custom structures, applies an audit-derived reactivation boundary, reports exact-existing and non-identical overlapping periods without modifying them, copies the current amount into new obligations, uses database-enforced idempotency, and writes one same-transaction audit event per inserted obligation. No historical backfill, worker, scheduler, lifecycle mutation, payment, or frontend work is included.
- **Phase 4F implemented:** Read-only `GET /api/v1/workspaces/{workspace_id}/fee-obligations` and `GET /{obligation_id}` return lifecycle and PostgreSQL-derived settlement values from `fee_obligation_balances`, joined to student name/status. Filters cover student, lifecycle, settlement, due-date range, and student status; pagination is bounded and stable. Materialization now orders activation events by audit sequence, records new activation timestamps with PostgreSQL `clock_timestamp()` after the row lock, and reports partial first/last periods with explicit reasons.
- **Phase 4G implemented:** `POST /api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}/waive` and `/cancel` implement `active → waived` and `active → cancelled` as explicit human decisions. Both require a trimmed reason (max 1000), `MANAGE_FEES`, a row lock, and same-transaction audit. Waiver persists `waived_reason`; cancellation preserves its reason in audit. Fully paid obligations cannot be waived, posted allocations block cancellation, reversed allocations do not, and terminal-state opposites return 409. Existing allocations and PostgreSQL-derived settlement values are never modified by these endpoints.
- **Phase 4H implemented:** `POST /api/v1/workspaces/{workspace_id}/payments/manual` records one manual `ImportedTransaction` (`origin = manual`) and one posted `PaymentAllocation` against one obligation. It requires `MANAGE_FEES`, strict integer paise, ISO date, optional bounded reference, and an `Idempotency-Key`. The obligation row is locked before reading `fee_obligation_balances`; waived/cancelled/fully paid obligations and over-allocations are rejected. Idempotent replay returns the stored response; same-key changed bodies/endpoints conflict; the idempotency record, transaction, allocation, audit, and outbox commit atomically. Manual records are never presented as bank-verified.
- Derived outstanding/paid/overdue calculations and reporting queries.
- Audit event listing and filtering.
- Frontend screens for the remaining fee/payment/reconciliation workflows.

### Acceptance criteria

1. Boundary tests for 0, 1 paise, exact balance, partial, over-allocation, negative, and large values pass. **Met for Phase 4C fee-structure validation, Phase 4E materialization snapshots, and Phase 4H manual-payment allocation boundaries.**
2. Obligation status is derived from posted allocations; no client can set it directly. **Met: Phase 4E writes only lifecycle `active`; Phase 4F reads settlement from `fee_obligation_balances`; Phase 4H posts allocations without client-supplied settlement state.**
3. Every financial mutation appends an audit event in the same transaction. **Met for Phase 4E materialization, Phase 4G waiver/cancellation, and Phase 4H manual payments (plus same-transaction outbox).**
4. Waiver/cancel/reversal append history; nothing is silently rewritten. **Met for Phase 4G waiver/cancel transitions; allocation reversals remain pending.**
5. Cross-workspace access is denied with tests. **Met for Phase 4A student routes, Phase 4C fee-structure routes, Phase 4E materialization, Phase 4F obligation reads, Phase 4G lifecycle actions, and Phase 4H manual payments.**
6. UI totals match server-derived values on seeded data. **Not met; no financial totals UI exists yet. Student management is integrated but exposes no totals.**
7. No floats appear in storage, schemas, or authoritative arithmetic. **Met for Phase 4C fee-structure validation, Phase 4E materialization snapshots, and Phase 4H manual payments.**

### Phase 4A evidence

- `GET|POST /api/v1/workspaces/{workspace_id}/students`, `GET|PATCH /{student_id}`, `POST /{student_id}/archive`, `POST /{student_id}/restore`.
- Search, active/archived/all filtering, stable ordering, bounded pagination (max 100 with defensive offset validation), trimmed input, Pydantic/DB length validation, and phone formats requiring at least three digits.
- Owner/admin/tutor manage; viewer reads; unauthenticated requests are rejected; foreign-workspace and forged workspace attempts are denied.
- Every successful mutation appends exactly one audit event in the same transaction; no-op archive/restore/update adds no event; audit failure rolls back create/update/archive/restore.
- Archive/restore use row-level locking; independent concurrent transactions produce one transition and one audit event.
- Tests run against the real `dueboard_app` role and confirm RLS isolation.
- No migration was required; the existing `students` table and policies are used unchanged.

### Phase 4B evidence

- Students screen uses the real list/get/create/update/archive/restore endpoints through the existing `ApiClient` and Zod response validation.
- Search is explicit (submit), status filters reset pagination, and page size is bounded at 25 (within the backend max 100).
- Query keys include workspace and filters; mutations invalidate only the current workspace's student queries; switching workspaces never reuses the previous workspace's records.
- Create/edit forms enforce backend-aligned trimming, length, email and digit-containing phone validation; explicit optional clears are sent as `null`; workspace/status/archived fields are not editable.
- Archive requires confirmation and explains profile/financial-history preservation; restore uses the real endpoint. No physical deletion exists.
- Viewer roles see records/details but no mutation controls; owner/admin/tutor see mutations. Demo mode shows an honest notice and makes zero student API requests.
- Frontend tests: 127 Vitest tests and 27 Playwright tests (normal fixture/intercepted API + real-backend demo). Student-specific tests cover contracts, query keys/parameters, loading/empty/error/retry, search/filter/pagination, create, edit/clear, details, archive/restore, viewer/role controls, workspace switching, API failure and demo isolation.
- Evidence: `docs/evidence/phase4b/`.

### Phase 4C evidence

- `GET|POST /api/v1/workspaces/{workspace_id}/fee-structures`, `GET|PATCH /{fee_structure_id}`, `POST /{fee_structure_id}/activate`, `POST /{fee_structure_id}/deactivate`.
- List supports `student_id`, `active`/`inactive`/`all` status (default active), bounded pagination (max 100 with defensive offset validation), and stable `created_at`/`id` ordering.
- Create accepts authoritative integer paise only; floats, booleans, zero, negative, out-of-BIGINT values, invalid cadence/due-day/date values, end-before-start, unknown fields, and injected `workspace_id`/`is_active` are rejected.
- Partial update preserves omitted fields, permits explicit `null` only for `end_date`, rejects null for required fields, and validates the resulting complete structure including the date range. Updates never rewrite fee obligations.
- Activations/deactivations are idempotent and audit only real transitions. The current specifications define no active-student precondition for activation, so none is invented; archived students remain eligible for the existing API contract.
- Owner/admin/tutor manage; viewer reads; unauthenticated and demo-token requests are rejected; foreign-workspace IDs return non-enumerating 404s; forged workspace identifiers cannot authorize access.
- Every actual mutation appends exactly one audit event in the same transaction with safe state (amount paise, cadence, due day, date range, active flag) and field names only; no student PII. No-ops add no event; audit failure rolls back create/update/activate/deactivate.
- Updates, activation, and deactivation use `SELECT ... FOR UPDATE`; concurrent repeated transitions produce one logical transition and one audit event.
- Tests run against the real `dueboard_app` role and verify workspace isolation, missing-context emptiness, non-superuser/NOBYPASSRLS execution, and rejection of a cross-workspace student reference by the composite foreign key.
- No migration was required; the existing `fee_structures` table, constraints, and RLS policies are used unchanged. `alembic check` reports no drift.

### Phase 4D design evidence

- [ADR 0020 — Fee Obligation Period Semantics and Materialization Contract](DECISIONS/0020-fee-obligation-period-semantics.md) is **Accepted**.
- The ADR compares calendar-aligned and rolling monthly/quarterly periods, start/end and partial-period treatment, due-date interpretation, custom cadence, forward-only edits, activation/deactivation, horizon/backfill, idempotency, audit, and RLS implications.
- Approved policy: calendar months/quarters; inclusive boundaries; skip partial periods without proration; due day in the first month of the period; custom excluded; current-plus-next automatic horizon; explicit bounded backfill deferred; database-enforced idempotency; overlap safeguard; audit-derived reactivation boundary.
- Phase 4D was design-only. Phase 4E implements the approved automatic path; historical backfill, obligation lifecycle actions, payments, workers, and frontend remain later milestones.

### Phase 4E evidence

- `POST /api/v1/workspaces/{workspace_id}/fee-structures/{fee_structure_id}/materialize` requires `MANAGE_FEES`, rejects unauthenticated/demo-token requests, returns 403 for viewers, and returns non-enumerating 404s for foreign workspaces/structures.
- The pure `calendar-v1` calculator derives the current and next complete calendar months/quarters, inclusive boundaries, full-period containment, monthly/quarterly due dates, custom skipping, and no proration.
- The service locks the fee-structure row, re-checks active state, uses the latest `fee_structure.activated` audit timestamp converted to the workspace timezone, copies the current amount, handles exact-existing and non-identical overlapping periods without modification, and relies on the structured partial unique index plus `INSERT ... ON CONFLICT DO NOTHING`.
- One `fee_obligation.materialized` audit event is appended per inserted obligation in the same transaction, with safe period/amount metadata and no student PII. Existing, overlapping, inactive, custom, and no-op runs append no audit for skipped periods.
- Tests: 32 pure period-calculation cases and 26 PostgreSQL integration/API/RLS/concurrency cases.
- No migration was required; the existing `fee_obligations` schema, constraints, composite foreign keys, and RLS policies are used unchanged.
- Historical backfill, obligation listing/lifecycle actions, payments, allocations, reconciliation, reports, workers/schedulers, and Fee Ledger frontend work remain pending.

### Phase 4F evidence

- `GET /api/v1/workspaces/{workspace_id}/fee-obligations` supports `student_id`, `lifecycle_status`, `settlement_status`, `due_from`, `due_to`, `student_status`, `page`, and `page_size` filters with defaults `all` for the status filters and page size 25 (max 100).
- `GET /api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}` returns the same authoritative fields, with non-enumerating 404s for missing and foreign-workspace IDs.
- Responses join `fee_obligation_balances` (security-invoker view) to students for name/status and return no student phone/email/guardian/notes. `paid_paise`, `outstanding_paise`, and `settlement_status` come only from the view.
- List/detail tests create real posted allocations and verify pending, partially paid, paid, waived, and cancelled settlement values with exact integer paise; list, detail, and direct view reads agree.
- Owner/admin/tutor/viewer can read; unauthenticated and demo-token requests are rejected; forged workspace query parameters do not authorize access; RLS/`NOBYPASSRLS` is verified with the real `dueboard_app` role and missing/foreign workspace context.
- Phase 4E hardening orders reactivation by audit sequence, records new activation timestamps with `clock_timestamp()` after the fee-structure row lock, and returns partial-period skip explanations (`partial_start`, `partial_end`, `partial_start_and_end`) without inserting or auditing them.
- Tests: 24 Phase 4F tests (12 ledger API, 5 pure partial-period cases, 7 materialization hardening/partial cases). Total backend suite: 401.
- No migration was required; existing indexes, the security-invoker view, and its grants are used unchanged.

### Phase 4G evidence

- `POST /api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}/waive` and `/cancel` require `MANAGE_FEES`; owner/admin/tutor may transition, viewer receives 403, and unauthenticated/demo-token requests are rejected.
- Transition service under `backend/app/domain/fees/obligation_lifecycle.py` locks the obligation row with `SELECT ... FOR UPDATE`, verifies workspace ownership in the query, evaluates lifecycle and posted allocations under the lock, updates state, and appends one audit event in the same transaction.
- Waiver persists a trimmed reason (max 1000) in `waived_reason`; cancellation preserves its reason in `fee_obligation.cancelled` audit metadata. No new reason column or migration was added.
- `active → waived` and `active → cancelled` are supported. Terminal opposites return 409, repeated same actions are idempotent no-ops with no duplicate audit, and no reactivation endpoint exists.
- Fully paid obligations cannot be waived. Any posted allocation blocks cancellation; reversed allocations do not count and remain preserved. Partial payments may be waived while allocations and view-derived paid/outstanding values remain unchanged.
- Audit events are `fee_obligation.waived`/`fee_obligation.cancelled` with actor, workspace/entity identity, before/after lifecycle state, and reason metadata; no student PII is added. Audit failure rolls back the state change.
- Tests: 35 new PostgreSQL service/API/RLS/concurrency tests (waiver, cancellation, terminal conflicts, idempotency, fully paid, posted/reversed allocations, reason persistence/validation, audit rollback, concurrent same/opposite actions, all roles, tenant isolation, `dueboard_app` RLS/`NOBYPASSRLS`). Total backend suite: 436.
- No migration was added; the existing obligations table, checks, view, indexes, and grants are used unchanged.

### Phase 4H evidence

- `POST /api/v1/workspaces/{workspace_id}/payments/manual` requires `MANAGE_FEES`; owner/admin/tutor may record, viewer receives 403, and unauthenticated/demo-token requests are rejected.
- Strict body validation covers UUID, positive BIGINT paise (no floats/booleans), ISO date, optional trimmed reference (max 200), and unknown/protected fields. An `Idempotency-Key` header is required and bounded to 8–128 characters.
- The service locks the obligation row with workspace ID in the query, reads `outstanding_paise` from `fee_obligation_balances`, rejects non-active, fully paid, and over-allocation cases, and creates exactly one manual `ImportedTransaction` plus one posted `PaymentAllocation`. No `StatementImport` or bank fingerprint is fabricated.
- Idempotency uses the existing `idempotency_keys` model plus a workspace/key advisory transaction lock. Same key/body replays the stored response; changed body/endpoint conflicts; different keys/workspaces remain independent; expired rows are replayed/conflicted, never recycled; idempotency, transaction, allocation, audit, and outbox commit or roll back together.
- One `payment.manual_recorded` audit event and one matching outbox event are written in the same transaction with IDs, origin, and integer amount only; reference text and student PII are omitted.
- Concurrent partial payments cannot over-allocate; exact-balance races allow one allocation; manual payment serializes with waiver/cancellation; audit/outbox failure rolls back everything.
- Tests: 49 new PostgreSQL service/API/RLS/concurrency tests. Total backend suite: 485.
- No migration was added; existing tables, indexes, constraints, view, and grants are used unchanged.

## Phase 5 — Reconciliation

**Goal:** Import statements, propose matches, and let a human confirm or reject safely.

### Work

- Statement upload/preview/commit with validation, normalization, checksums, and duplicate detection.
- Versioned deterministic candidate scoring with stored signals.
- Unmatched/review queue and candidate explanation UI.
- Confirm/reject with authorization, idempotency keys, row locking, atomic allocation + audit + outbox.
- Reconciliation history and duplicate/allocated handling. Receipt rendering is completed in Phase 7, but its data may only derive from the confirmed allocation created here.

### Acceptance criteria

1. Preview never writes committed transactions; commit only writes validated rows.
2. Same file re-upload creates no duplicate transactions.
3. Overlapping fingerprints are flagged, not silently dropped.
4. Candidate generation is deterministic and idempotent; score version stored.
5. Suggestion creation leaves payment and obligation status unchanged.
6. Confirm requires authorization and an idempotency key; repeated/concurrent requests create exactly one allocation.
7. Confirm is atomic: rollback leaves no allocation, audit, or outbox row.
8. Receipt cannot be issued for an unconfirmed candidate.
9. Rejection records actor/time/note and does not change obligations.
10. Isolation, boundary, and failure tests pass.

## Phase 6 — AI

**Goal:** Bounded, server-only assistance that improves interpretation without financial authority.

### Work

- Provider adapter for Token Factory Chat Completions with timeout, typed errors, and JSON schema validation.
- Context builder with redaction; no full statements or phone numbers.
- Agents: Intake, Reconciliation Assistant, Analysis, Communication; deterministic orchestrator.
- `agent_runs` metadata with hashes and token/latency, no prompts.
- Evaluation dataset and regression fixtures.
- Explicit UI labels for AI-generated proposals; human approval for any consequential action.

### Acceptance criteria

1. Provider key exists only server-side; tests and code prove it is not exposed to the frontend.
2. Every model response is schema-validated; malformed output is rejected without side effects.
3. Prompt injection in imported text cannot alter instructions, call tools, or mutate state.
4. AI outage/timeout leaves manual workflows fully functional.
5. No AI tool has write access to financial state or SQL/code execution.
6. Reconciliation explanations include evidence and uncertainty, and never confirm.
7. Evaluation suite passes with mocked/recorded responses in CI.
8. Logs and `agent_runs` contain no prompts, PII, or statement text.

## Phase 7 — Notifications and reports

**Goal:** Useful follow-up and reporting without false delivery claims.

### Work

- Reminder composition/preview using approved fields; optional AI drafting behind approval.
- `wa.me` link builder; record link-opened, never “delivered.”
- Outbox worker for reminders/receipts/exports with idempotent consumers and retry/error recording.
- Receipts view/print.
- Reports: collection summary, outstanding aging, per-student history; CSV export with formula-injection protection.
- Charts with Recharts.

### Acceptance criteria

1. Reminder never auto-sends and never claims delivery without a verified provider.
2. “Marked sent by user” is labelled as a human claim.
3. Worker processes duplicate events idempotently; failures are visible and retryable.
4. Receipt is derived only from a confirmed allocation.
5. Reports match SQL-derived totals and are covered by tests.
6. CSV exports are safe against formula injection.
7. Manual flows work with the worker stopped; outbox backlog is observable.

## Phase 8 — Reliability and security

**Goal:** Prove the invariants and controls under failure, concurrency, and attack.

### Work

- Authorization/isolation matrix completion.
- Financial invariant, idempotency, and concurrency suites.
- Error handling, logging redaction, rate limits, security headers.
- Backup/restore and retention procedures (documented and tested where environment allows).
- Playwright E2E for the critical journey.
- Performance checks for dashboard/ledger/import.
- AI failure-injection tests.

### Acceptance criteria

1. All security acceptance tests in `SECURITY.md` pass.
2. Concurrent confirmations cannot create duplicate or over-allocated payments.
3. E2E demo journey passes at desktop and 360px.
4. No secret/PII appears in logs or error responses in tests that assert on them.
5. Backup restore is documented and exercised; limitations are stated.
6. Health/readiness and graceful degradation are verified.
7. Performance targets are measured and recorded; misses are documented honestly.

## Phase 9 — Production deployment

**Goal:** A working public demo and real deployment path.

### Work

- Production Dockerfiles for API and worker.
- Vercel frontend configuration; Railway API/worker; Supabase migrations, auth, storage, JWKS.
- Environment/secrets configuration and health checks.
- CI/CD deployment workflow with manual approval where appropriate.
- Deployment and rollback documentation; smoke test.

### Acceptance criteria

1. Public demo loads with synthetic data and completes import → reconcile → confirm → receipt.
2. No homelab dependency; demo works with local infra offline.
3. API and worker start from immutable images with health checks.
4. Migrations run as the migrator role against production and are recorded.
5. Secrets live only in platform stores; no production key in the repo or bundle.
6. Rollback and backup/restore procedures are documented and at least one is exercised.
7. README/docs match the deployed state.

## Phase 10 — Homelab and portfolio extension

**Prerequisite:** Phase 9 complete and stable. This phase must not destabilize the public demo.

### Work

- Docker-based homelab profile; K3s; Caddy with an explicit ingress decision.
- Kafka and Valkey only where justified, behind adapters; never as financial source of truth.
- OpenTelemetry, Prometheus, Grafana, Loki/Alloy with redaction.
- Outbox-to-Kafka bridge and idempotent consumer experiments.
- Recovery, failure-injection, and load demonstrations.
- Clearly scoped PQC audit-checkpoint prototype (Ed25519 + ML-DSA-65), experimental only.
- Engineering case study with measured results and honest limitations.

### Acceptance criteria

1. Same application image runs in the homelab profile without forking domain logic.
2. Observability shows real measurements; dashboards are not decorative.
3. Documented experiments demonstrate duplicate-event idempotency, backlog recovery, and Valkey-loss reconstruction from PostgreSQL.
4. PQC prototype documents tampering/key/version tests and clearly states it does not make the app quantum-safe.
5. Public demo remains independent and available.

## Cross-cutting dependencies and secrets

| Dependency | Needed by | Status |
|---|---|---|
| GitHub Actions enabled | Phase 1 | Active; Phase 1 and 2 push/PR runs passed |
| Supabase project (URL, anon key, JWKS, DB URLs) | Phase 2 | Not provisioned; verifier tested with mocked JWKS only |
| Supabase service-role key (server only) | Later storage/operations | Not configured; never used for request authorization |
| Private storage bucket | Phase 5 | Not provisioned |
| Vercel project | Phase 9 | Not linked |
| Railway project (API + worker) | Phase 9 | Not linked |
| Token Factory API key + model | Phase 6 | Key present in local agent config; **must be moved to server secret store, never committed** |
| Demo seed data | Phase 2 | Created deterministically (`demo.v1`); hidden from ordinary app access |
| Demo authorization boundary | Phase 3 closeout + Phase 5/7/9 journey | ADR 0019 remains Proposed; Phase 3A database/role/RLS, Phase 3B session API/cleanup CLI, and Phase 3C frontend demo mode implemented and tested; scheduler, demo business-data APIs, financial workflows, and public enablement not implemented; demo flags default false |

## Open uncertainties

1. Partial-payment semantics: the MVP allocates a whole transaction to one obligation; splitting one transaction across obligations is deferred and requires a schema ADR. Phase 4/5 implement the workflow with tests.
2. Bank CSV format coverage: start with a documented generic column mapping; do not claim universal bank support.
3. Supabase plan/database version and pooling behavior; confirm when provisioned.
4. Railway runtime limits and worker scaling; confirm before Phase 9.
5. Audit hash chaining remains a later-phase decision; append-only audit and per-workspace sequencing are implemented.
6. Real tutor validation of the reconciliation pain point is still a hypothesis.
7. Live Supabase JWKS behavior and asymmetric signing must be verified before production.

## Definition of done for the MVP

A tutor can use synthetic or authorized data to import fee records, import a statement, review evidence-backed suggestions, confirm a match, see the correct outstanding balance, issue a receipt, and prepare a reminder — without AI making a financial decision and without relying on homelab services.
