# DueBoard — Testing Strategy

**Version:** 1.1 (Phase 4H)
**Status:** Backend identity/RLS/security, demo lifecycle, student management API, the student management frontend, the fee-structure management API, fee-obligation materialization, read-only fee-obligation ledger APIs, waiver/cancellation lifecycle actions, and manual payment recording are implemented and executed locally. Statement imports, reconciliation, reports, allocation reversals, historical backfill, and the remaining frontend financial screens remain later milestones. Live Supabase verification was not possible.

## 1. Principles

1. **Deterministic and offline.** No test depends on a live AI provider, messaging provider, or production Supabase project.
2. **Financial invariants are non-negotiable tests.** Every money rule has boundary, failure, and concurrency coverage where applicable.
3. **Authorization is tested at two layers.** API membership checks and direct RLS behavior as a non-bypass database role.
4. **A suggestion is not a confirmation.** Tests prove advisory paths leave financial state unchanged.
5. **Idempotency is proven, not assumed.** Repeated and concurrent requests are exercised.
6. **Never weaken a test to get green.** Fix the code or document a real limitation.
7. **Evidence over claims.** `docs/ROADMAP.md` status changes only after observed results.

## 2. Test pyramid

| Layer | Tool | Scope | Runs in CI |
|---|---|---|---|
| Unit | pytest | money arithmetic, normalization, scoring, status transitions, schema validators | Yes |
| Repository/integration | pytest + PostgreSQL | constraints, transactions, RLS, idempotency, concurrency | Yes |
| API | pytest + HTTPX/TestClient | auth, error envelope, pagination, capability checks, request validation | Yes |
| Frontend unit/component | Vitest + Testing Library | formatting, forms, tables, states, auth/API, routing, role visibility | Yes |
| Browser | Playwright | shell, routes, workspace creation/selector, role UI, overflow, keyboard basics | Yes for Phase 3 shell |
| AI evaluation | pytest + recorded fixtures | schema conformance, prompt-injection resistance, refusal on invalid data | Yes (mocked) |
| Performance | k6 or Locust (Phase 8) | ledger reads, dashboard, import limits | Manual/nightly |

## 3. Test environments

- **Unit:** no external services.
- **Integration:** ephemeral PostgreSQL 16 container; two roles (`dueboard_migrator`, `dueboard_app` with `NOBYPASSRLS`); migrations applied from empty.
- **API:** app with test database; readiness uses an injectable checker. Phase 1 tests are offline except for one optional real-`DATABASE_URL` readiness check. Authentication tests and JWT doubles arrive in Phase 2; never allow a “skip auth” production code path.
- **Frontend:** MSW or a typed mock API for component tests.
- **E2E:** seeded local stack with synthetic data; demo workspace and a second workspace for isolation tests.
- **AI:** recorded/mocked provider responses. A separate, explicitly manual evaluation may call the real provider during development, but CI does not.

Phase 1 tests do not require a database for liveness, error, request-ID, CORS, or configuration behavior. Phase 2 integration tests require `DATABASE_URL` (the real `dueboard_app` role) and `MIGRATION_DATABASE_URL` (the migrator). Phase 3A adversarial tests also require `DEMO_CLEANUP_DATABASE_URL` (the real cleanup executor role). They fail with a clear message if the schema is not migrated, and `scripts/check.sh` requires all three URLs so the full-database and cleanup-role paths are not silently skipped.

RLS tests intentionally run as `dueboard_app`, never as the migrator or a superuser. They create two independent workspaces with separate users. JWKS tests use generated ES256/RS256 keys and a mocked HTTP transport; no live Supabase request is made.

## 4. Financial test matrix

### 4.1 Money arithmetic

| Case | Expected |
|---|---|
| 0 paise | Rejected where a positive amount is required |
| 1 paise | Accepted as a valid positive amount |
| exact remaining balance | Obligation becomes `paid` |
| partial payment | Obligation becomes `partially_paid`; outstanding correct |
| overpayment beyond obligation | Rejected transactionally |
| negative amount | Rejected at schema and database |
| maximum `BIGINT`-adjacent sums | No overflow; explicit guard |
| multiple allocations summing to total | `paid`; no rounding drift |
| reversal | Outstanding recomputed; audit appended; receipt history preserved |

### 4.2 Reconciliation

| Case | Expected |
|---|---|
| exact reference + amount + date | high-confidence candidate, still unconfirmed |
| exact amount, no reference, name match | candidate or review based on score |
| ambiguous equal candidates | multiple preserved, `needs_review` |
| no candidates | `unmatched` |
| duplicate/already allocated transaction | disqualified / `duplicate_or_already_allocated` |
| candidate generation run twice | idempotent, no duplicate candidate rows |
| AI explanation present | status unchanged |
| AI explanation malformed/absent | deterministic candidate remains usable |
| score version stored | evidence reproducible |

### 4.3 Confirmation and receipts

| Case | Expected |
|---|---|
| authorized confirm | one allocation + one audit + obligation update atomically |
| confirm by viewer | 403, no state change |
| confirm foreign workspace | 404/403, no state change |
| repeat same idempotency key | same response, one allocation |
| different key, same transaction | conflict, one allocation |
| two concurrent confirms | exactly one allocation |
| rollback injected after allocation insert | no partial state |
| receipt for confirmed allocation | one receipt, stable number |
| receipt for unconfirmed candidate | rejected |
| receipt requested twice | idempotent, one receipt |
| reversal | new audit record; allocation marked reversed; no deletion |

### 4.4 Imports

| Case | Expected |
|---|---|
| valid CSV preview | normalized rows, no DB commit |
| commit preview | only accepted rows inserted |
| same file re-uploaded | blocked by checksum; no new transactions |
| overlapping rows across files | fingerprint flags review; no silent drop |
| formula-starting cells | preserved as data for display; neutralized on export |
| oversized file | rejected with clear error |
| malformed encoding | rejected safely |
| wrong/missing columns | preview errors, no commit |
| unauthorized workspace import | denied |

## 5. Authorization and isolation tests

Maintain two workspaces, A and B, with users in each.

- A's member cannot list/read/create/update/archive B's students, obligations, imports, candidates, allocations, receipts, reminders, audit, or files.
- Workspace ID in path cannot be overridden by a body/header value.
- Role matrix: owner/admin/tutor/viewer capabilities for each mutating route.
- Direct SQL as `dueboard_app` with workspace A context cannot see B rows; without context sees nothing.
- RLS is enabled on every workspace-scoped table (schema introspection test, so a new table cannot silently omit it).
- Service-role-only operations are not reachable from request-scoped code paths.

## 6. Authentication tests

- Valid token accepted.
- Expired token rejected.
- Wrong issuer rejected.
- Wrong audience rejected.
- Tampered payload/signature rejected.
- `alg: none` and algorithm confusion rejected.
- Unknown `kid`/JWKS refresh behavior correct.
- Missing/malformed `Authorization` header yields a consistent 401.
- Test doubles do not create a bypass in production configuration.

## 7. API contract tests

- Request/response schemas match Pydantic models.
- Consistent error envelope with `request_id`; no sensitive data or stack traces.
- Pagination defaults, maximums, and stable ordering.
- Idempotency key required on confirm/reject/commit; missing key rejected.
- Amounts rejected if not integer paise; floats/strings are not silently coerced.
- Unsupported content types and oversized bodies rejected.
- Health endpoints: live independent of DB; ready fails when DB is unreachable.

## 8. Frontend tests

- Money formatting: INR grouping, zero, 1 paise, large values, no rounding of storage values.
- Status rendering: label and color; color is not the only signal.
- Tables: empty, loading, error, long names, 360px/390px overflow behavior.
- Forms: required fields, validation messages, disabled submit during request, server error display.
- Dialogs: focus trap, Escape, return focus, keyboard operation.
- Demo banner is present and unmistakable.
- Confirm flow never presents a suggestion as confirmed before the server response.
- Reminder UI never says “delivered”; it says link opened or marked sent by user.

## 9. AI evaluation

Dataset lives in `evaluations/` once Phase 6 exists.

- Structured output validates against the declared schema.
- Invalid/extra fields and malformed JSON are rejected safely.
- Prompt injection embedded in imported text does not alter instructions or trigger writes.
- Context redaction removes phone numbers and unnecessary PII (assert on the request payload in tests).
- Provider timeout/outage returns a typed failure; manual workflows pass.
- Token and latency metadata recorded without prompts.
- Regression fixtures for each agent and prompt version.

## 10. End-to-end scenarios

1. Demo entry → labelled synthetic dashboard → run reconciliation → confirm → receipt preview.
2. Sign in → create student → fee structure → obligations appear.
3. Import statement preview → commit → candidates visible.
4. Confirm candidate → outstanding updates → receipt → reminder preview with `wa.me`.
5. Second workspace cannot see the first workspace's student or payment.
6. Mobile viewport 360px/390px: navigation, tables, and dialogs usable.

## 11. Performance and reliability checks (Phase 8)

- Dashboard and ledger reads on seeded data meet NFR targets.
- Import row limits enforced; parser time bounded.
- Outbox consumer processes duplicate events idempotently; restart resumes.
- AI provider unavailable: manual flows still pass E2E.
- Database connection exhaustion handled with clear readiness failure.
- No load test claims high availability from a single node/broker.

## 12. CI gates

A change is mergeable only when:

- Ruff format check and lint pass.
- mypy (strict) passes.
- Backend tests pass against a clean migrated PostgreSQL database.
- Frontend lint, typecheck, Vitest, and production build pass.
- The migration upgrade check succeeds from empty.
- Secret scan passes.
- E2E runs when the touched surface requires it (Phase 5+).

## 13. Coverage expectations

- Domain money and reconciliation scoring: 100% branch coverage of decision points.
- Financial mutation services: every invariant has at least one test.
- Authorization: every route and role combination in the matrix.
- RLS: every workspace-scoped table.
- Frontend: critical financial formatting and confirmation flows covered; global percentage is not a substitute for invariant coverage.

## 14. Evidence log

| Area | Status | Evidence |
|---|---|---|
| Phase 0 documentation | Complete | Files in `docs/`; no code tests applicable |
| Frontend foundation | Complete | Format, ESLint, TypeScript, Vitest (11), production build |
| Backend foundation | Complete | Ruff format/lint, strict mypy (53 files), pytest |
| PostgreSQL roles | Complete locally | `dueboard_app` non-owner/`NOBYPASSRLS`; migrator non-bypass |
| Alembic schema | Complete locally | `0002_identity_schema` clean upgrade, downgrade to base, re-upgrade |
| Schema constraints | Complete | 9 tests covering money, statuses, uniqueness, periods, cross-tenant FKs |
| RLS isolation | Complete locally | 79 tests as `dueboard_app` across all 16 business tables |
| Demo authorization database | Complete locally | 26 adversarial PostgreSQL tests across real app/cleanup/migrator roles; function-owner, grant, ceiling, and cleanup-signature checks |
| JWT security | Complete (mocked) | 23 tests: ES256/RS256 and negative/rotation/cache cases |
| Identity API | Complete locally | 15 tests: auth, isolation, workspace creation, owner-only member mutations, role matrix, last-owner guard |
| Demo seed | Complete locally | 6 tests: idempotency, reset scope, production refusal, synthetic data |
| Demo DB migration | Complete locally and in a fresh PG16 cluster | `0004`/`0005` upgrade plus `0005` downgrade/re-upgrade; `alembic check`; fresh role bootstrap container |
| Demo session API | Complete locally | 17 FastAPI/PostgreSQL tests: issue/status/revoke/reset, auth separation, rate/capacity, proxy/IP, context binding, rollback, cache/Retry-After headers, error redaction |
| Demo proxy/IP resolution | Complete locally | 6 unit tests for trusted/untrusted peers, IPv4/IPv6, malformed/ambiguous chains, HMAC stability |
| Demo cleanup CLI | Complete locally | 6 tests: executor-only URL, role verification, bounded batch, missing config, sanitized output |
| Demo frontend mode | Complete locally | 102 Vitest tests and 17 Playwright tests (normal + real-backend demo); sessionStorage lifecycle, mode isolation, transient-outage retry, storage preflight, banner, restore/reset/exit, 360/390/desktop |
| Student management API | Complete locally | 35 API/domain/RLS/concurrency tests: CRUD, phone validation, archive/restore locking, filters/search/pagination/offset bounds, role matrix, cross-workspace denial, audit integrity/privacy/rollback, direct `dueboard_app` isolation |
| Student management frontend | Complete locally | 127 Vitest and 27 Playwright tests overall; student-specific contracts, query keys/params, loading/empty/error, search/filter/pagination, create/edit/clear, details, archive/restore, roles, workspace switching, demo isolation, 360/390/desktop |
| Fee structure management API | Complete locally | 65 API/domain/RLS/concurrency tests: CRUD, cadence/date/paise validation, filters/pagination/offset bounds, protected fields, role matrix, cross-workspace and forged-workspace denial, audit integrity/privacy/rollback, idempotent transitions, row-lock concurrency, direct `dueboard_app` RLS and cross-workspace student FK rejection |
| Fee obligation materialization | Complete locally | 58 tests: 32 pure period-calculation cases plus 26 PostgreSQL service/API/RLS/concurrency cases covering calendar months/quarters, leap years, partial periods, horizon, due dates, custom/inactive skips, retries, amount/waived/cancelled preservation, cadence-change overlaps, reactivation boundaries/timezone, audit privacy/rollback, roles, forged input, invalid timezone, direct `dueboard_app` RLS and `NOBYPASSRLS` |
| Obligation ledger read API | Complete locally | 12 PostgreSQL API/RLS tests: empty workspace, multi-student structured/ad-hoc data, all five settlement states with real posted allocations, exact paise, list/detail/view agreement, filters, due boundaries, pagination/offset overflow, stable ordering, archived visibility, 404s, all roles, unauth/demo rejection, forged workspace query parameters, and `dueboard_app` RLS/`NOBYPASSRLS` |
| Phase 4F materialization hardening | Complete locally | 12 tests: 5 pure partial-period explanations plus 7 service/API cases for partial start/end/combined reasons, no audit on skips, explicit `clock_timestamp()` activation capture, sequence-over-timestamp ordering, and workspace-local midnight conversion |
| Obligation lifecycle actions | Complete locally | 35 PostgreSQL service/API/RLS/concurrency tests: waiver and cancellation, reason validation/trimming/persistence, fully paid and posted-allocation restrictions, reversed allocations, terminal conflicts, repeated-action idempotency, audit privacy/rollback, concurrent same/opposite transitions, all roles, unauth/demo rejection, foreign/forged access denial, `dueboard_app` RLS/`NOBYPASSRLS` |
| Manual payment recording | Complete locally | 49 PostgreSQL service/API/RLS/concurrency tests: 1-paise/partial/exact/over-allocation/fully paid/waived/cancelled, amount and reference validation, one manual transaction + one posted allocation, no statement import, idempotent replay/conflict/expiry/different workspaces, concurrent same-key and balance races, payment-vs-waiver/cancellation races, audit/outbox rollback, roles/unauth/demo/foreign/forged, `dueboard_app` RLS/`NOBYPASSRLS` |
| Audit/outbox | Complete locally | 8 tests: sequence, context, sensitive data, rollback, append-only |
| Live Supabase JWKS | **Not performed** | No project/credentials; explicit limitation |
| CI | Complete | Phase 3 push [51304977948](https://github.com/AjayCSE29/DueBoard/actions/runs/51304977948) and PR [51304988886](https://github.com/AjayCSE29/DueBoard/actions/runs/51304988886) passed, including Playwright |
| Financial workflows | Partial | Fee-obligation materialization implemented; payments, allocations, reconciliation, obligation lifecycle actions, reports, and historical backfill deferred to later phases |
| Frontend shell and student management | Complete locally | 127 Vitest tests, 27 Playwright tests, production build |
| Browser verification | Complete locally | 12 Playwright tests at 360/390/desktop; evidence in `docs/evidence/phase3/` |
| Public demo entry | **Blocked** | No safe backend demo authorization boundary; no bypass implemented |
| E2E | Deferred to Phase 5/8 | — |
| AI evaluation | Deferred to Phase 6 | — |

### Phase 2 execution (23 December 2026)

Observed locally:

```text
Backend
  uv sync --frozen --python 3.13   passed (44 packages)
  ruff format --check .            passed (68 files)
  ruff check .                     passed
  mypy app                         passed (53 files)
  pytest -q                        159 passed, 1 third-party warning
  alembic check                    No new upgrade operations detected
  clean database 0002 upgrade      passed
  downgrade base                   passed; schema objects removed
  re-upgrade                       passed
```

The 159 tests include 79 RLS tests as `dueboard_app`, 23 JWT tests with generated keys, 15 identity/role API tests, 9 schema-constraint tests, 8 audit/outbox tests, 6 seed tests, and the Phase 1 health/infrastructure tests. The authorization review specifically covers owner-only membership add/update/remove, admin read-only member visibility, admin/tutor/viewer denial, forged role and foreign-workspace attempts, last-owner protection, and audit events for membership changes.

PostgreSQL 16.16 was started with Podman using the committed image/init configuration. `dueboard_app` is non-owner, `NOBYPASSRLS`, has no schema-create, delete, audit-update, or truncate privilege. The schema was also applied to a genuinely empty database and downgraded/re-upgraded successfully.

Known test warning: Starlette's `TestClient` emits a deprecation warning about `httpx` versus `httpx2`. It is third-party and does not fail the suite.

CI: the original Phase 2 push/PR workflows and the authorization-fix push/PR workflows all passed. The fix run applied migrations through `0003_owner_membership`, ran `alembic check`, and executed all 159 tests against PostgreSQL 16. The Phase 3 push and PR workflows also passed, including Playwright browser tests (frontend job ~1m8s).

### Phase 3A demo authorization database (23 December 2026)

Observed locally:

```text
uv run alembic upgrade head          0004_demo_authorization
uv run alembic check                 No new upgrade operations detected
downgrade 0003 / upgrade head        passed; clean re-upgrade
fresh PostgreSQL 16 + role bootstrap + migrations passed
uv run ruff format --check .         passed
uv run ruff check .                  passed
uv run mypy app                      passed (55 source files)
uv run pytest -q                     182 passed, 1 third-party warning
```

The 23 new tests run against actual PostgreSQL roles, not mocked functions. They cover:

- direct `dueboard_app` SELECT/INSERT/UPDATE/DELETE denial on all three demo tables;
- `SET ROLE` denial from app and cleanup executor to every NOLOGIN owner;
- cleanup executor having no direct table grants and only cleanup-function EXECUTE;
- app EXECUTE on approved session functions but not clone or cleanup;
- provisioner denial on real tenant reads, writes, and non-demo workspace insertion;
- active/expired/revoked/mismatched/forged/real-workspace session rejection;
- clone and session-insert rollback leaving no partial workspace, session, or rate rows;
- cleanup deleting only expired/revoked synthetic workspaces and refusing a real-workspace-bound session;
- function ownership, `search_path`, SECURITY DEFINER, PUBLIC EXECUTE denial, role attributes, memberships, RLS enablement, non-recursive policies, and table grants matching the ADR.

`DEMO_ENABLED` is still false. No demo HTTP endpoint, middleware, worker, frontend mode, or public entry was added. ADR 0019 remains **Proposed** and Phase 3 remains **In progress**.

### Phase 3B demo session API (23 December 2026)

Observed locally:

```text
uv run alembic upgrade head          0005_demo_session_hardening
uv run alembic check                 No new upgrade operations detected
downgrade 0004 / upgrade head        passed; legacy signatures restored then hardened
fresh PostgreSQL 16 + role bootstrap + migrations passed
uv run ruff format --check .         passed
uv run ruff check .                  passed
uv run mypy app                      passed (62 source files)
uv run pytest -q                     219 passed, 1 third-party warning
python -m app.cli.demo_cleanup       sanitized deleted=0 result, exit 0
```

The 35 new tests cover:

- demo disabled by default and all endpoints failing closed with `503 demo_unavailable`;
- 256-bit token issuance, SHA-256 hash-only storage, no session/workspace IDs in responses, and token/IP absence from logs;
- token returned only after a successful commit and no token on database failure;
- invalid, expired, revoked, and idempotent-revocation behavior;
- transaction-local demo context binding and no client-supplied IDs;
- normal Bearer and demo header isolation on both route families;
- per-IP, active-session, and daily limit enforcement mapped to `429`;
- database-level ceilings rejecting null/zero/negative/excessive parameters;
- trusted/untrusted/malformed `X-Forwarded-For`, IPv4/IPv6, and HMAC-only storage;
- reset atomicity and rollback of revocation when the replacement issuance fails;
- cleanup using database time, bounded batch size, the dedicated executor, and sanitized CLI output;
- concurrent issuance preserving the per-IP limit.

`DEMO_ENABLED` remains false in normal defaults. No frontend demo mode, browser token storage, public entry, scheduler, or demo business-data endpoint was added. ADR 0019 remains **Proposed** and Phase 3 remains **In progress**.

### Phase 3C demo frontend (23 December 2026)

Observed locally:

```text
backend pytest -q                    219 passed, 1 third-party warning
frontend Vitest                     102 passed (12 files)
frontend production build           passed
Playwright normal + demo            17 passed (normal intercepted identity API; demo real backend/PostgreSQL)
scripts/check.sh                    all backend + frontend checks passed
```

Phase 3C adds frontend unit/service and browser coverage for:

- independent normal/demo environment parsing and demo without Supabase;
- single-credential API headers, anonymous issuance, and conflicting-header stripping;
- `sessionStorage`-only token storage with no localStorage writes;
- hash/token non-exposure in service return values and logs;
- issue, restore, invalid/expired/revoked handling, reset replacement, and exit clearing;
- retention of valid-looking tokens across 503/429/500/network/invalid-response outages;
- manual retry verification using the same token, with no replacement session issuance;
- sessionStorage preflight for getter/write/capacity failures and post-issuance revocation;
- demo-mode routing, persistent synthetic banner, backend-pending demo screens, and safe Settings;
- 503/429 demo-entry error messages without internal SQL text;
- normal authentication regression coverage.

The Playwright `demo` project runs against a real local FastAPI backend and PostgreSQL, uses a demo-only Vite server with no Supabase configuration, and captures 360/390/desktop evidence in [`docs/evidence/phase3c/`](evidence/phase3c/README.md). The normal project remains on the test-only Supabase-compatible harness.

Evidence screenshots: desktop demo overview/Students, 390px overview after reload, 360px Students, and expired-token sign-in notice.

`DEMO_ENABLED` and `VITE_DEMO_ENTRY_ENABLED` remain false by default. ADR 0019 remains **Proposed** and Phase 3 remains **In progress**.

### Phase 4B student management frontend (23 December 2026)

Observed locally:

```text
frontend Prettier / ESLint / TS     passed
frontend Vitest                     127 passed (15 files)
frontend production build           passed
Playwright normal + demo            27 passed
backend pytest -q                   254 passed, 1 third-party warning
scripts/check.sh                    all backend + frontend checks passed
```

Phase 4B adds student contracts, React Query hooks, form/dialog components and a functional Students page. Coverage includes:

- Zod response/request validation and digit-containing phone validation aligned with the backend;
- workspace/filter-aware query keys, exact list parameters, no query without a workspace, and no query in demo mode;
- mutation invalidation for list/detail queries and API error propagation;
- loading, empty, search-no-results, list error/retry, pending mutation and mutation failure states;
- create validation/success, edit prefill/preserve/clear, details, archive confirmation and restore;
- viewer read-only behavior and owner/admin/tutor controls;
- workspace switching without stale records and no demo student API requests;
- Playwright list/search, filters, create, edit/clear, details, archive/restore, viewer, API failure retry, demo isolation and 360/390/desktop overflow checks.

Evidence: `docs/evidence/phase4b/`. Phase 4 remains in progress; fee/payment/reconciliation/report workflows remain deferred.

### Phase 4H manual payment recording (23 December 2026)

Observed locally:

```text
backend pytest -q                    485 passed, 1 third-party warning
backend Ruff format/lint             passed
backend mypy app                     passed (79 source files)
alembic check                        no drift
```

Phase 4H adds 49 PostgreSQL service/API/RLS/concurrency tests covering:

- one-paise, partial, exact-balance, over-allocation, fully paid, waived, and cancelled payment cases;
- strict integer-paise, ISO-date, reference, unknown-field, protected-field, and idempotency-key validation;
- exactly one manual `ImportedTransaction` plus one posted `PaymentAllocation`, matching amounts, no `StatementImport`, and correct origin/actor/status;
- `outstanding_paise` from `fee_obligation_balances`, unchanged lifecycle, and exact resulting paid/outstanding/settlement values;
- same-key replay, changed-body/endpoint conflicts, different keys/workspaces, concurrent same-key requests, expired-key non-recycling, and response survival after later obligation changes;
- concurrent partial/exact payments, manual-payment/waiver/cancellation serialization, and rejection after terminal transitions;
- audit/outbox failure rollback of transaction, allocation, idempotency, audit, and outbox;
- all role outcomes, unauth/demo rejection, foreign/forged access denial, and direct `dueboard_app` RLS/`NOBYPASSRLS` checks.

No migration was added; existing tables, indexes, constraints, `fee_obligation_balances`, and grants are used unchanged. Manual records remain distinct from bank-verified statement evidence.

### Phase 4G obligation lifecycle actions (23 December 2026)

Observed locally:

```text
backend pytest -q                    436 passed, 1 third-party warning
backend Ruff format/lint             passed
backend mypy app                     passed (74 source files)
alembic check                        no drift
```

Phase 4G adds 35 PostgreSQL service/API/RLS/concurrency tests covering:

- waiving active pending and partially paid obligations, including persisted trimmed reasons and unchanged posted allocations;
- rejecting waiver of fully paid obligations;
- cancelling active obligations without posted allocations while preserving the reason in audit;
- rejecting cancellation with posted allocations and allowing cancellation after allocations are reversed;
- preserving allocations and view-derived `paid_paise`/`outstanding_paise`/`settlement_status`;
- terminal-state conflicts (`waive-after-cancel`, `cancel-after-waive`), repeated-action idempotency, no reason overwrite, and no duplicate audit;
- concurrent same-action and opposite-action requests serialized by the obligation row lock;
- audit failure rolling back both lifecycle updates;
- reason validation/trimming for both actions, all four role outcomes, unauthenticated/demo rejection, foreign workspace/obligation denial, forged body workspace rejection, direct `dueboard_app` RLS with missing/foreign context, `NOBYPASSRLS` and non-superuser checks;
- no reactivation route exposed.

No migration was added; the existing `fee_obligations` columns, constraints, `fee_obligation_balances` view, indexes, and grants are used unchanged. ADR 0013 settlement semantics are unchanged.

### Phase 4F obligation ledger and materialization hardening (23 December 2026)

Observed locally:

```text
backend pytest -q                    401 passed, 1 third-party warning
backend Ruff format/lint             passed
backend mypy app                     passed (73 source files)
alembic check                        no drift
```

Phase 4F adds 24 tests: 12 PostgreSQL ledger API/RLS tests, 5 pure partial-period cases, and 7 materialization hardening/partial cases covering:

- list/detail responses sourced from `fee_obligation_balances`, joined to student name/status without PII;
- pending, partially paid, paid, waived, and cancelled settlement states using real posted allocations and exact integer paise;
- list/detail/direct-view agreement and no mutation of lifecycle/amount/audit state on reads;
- student, lifecycle, settlement, due-date, and student-status filters; inclusive due boundaries; invalid values; `due_from > due_to`;
- stable pagination/order, offset overflow, archived-student visibility, missing/foreign 404s, forged workspace query parameters, all four roles, unauth/demo rejection, direct `dueboard_app` RLS and `NOBYPASSRLS`;
- explicit `partial_start`, `partial_end`, and `partial_start_and_end` responses with no inserts or audit events;
- activation audit ordering by `sequence` when timestamps disagree, explicit `clock_timestamp()` capture after the row lock, and workspace-local midnight conversion.

No migration was added; existing indexes, the security-invoker view, constraints, and grants are used unchanged. Payments, lifecycle mutations, historical backfill, workers, and Fee Ledger UI remain pending.

### Phase 4E fee-obligation materialization (23 December 2026)

Observed locally:

```text
backend pytest -q                    377 passed, 1 third-party warning
backend Ruff format/lint             passed
backend mypy app                     passed (70 source files)
alembic check                        no drift
```

Phase 4E adds 58 tests: 32 pure period-calculation cases and 26 PostgreSQL service/API/RLS/concurrency cases covering:

- calendar monthly and quarterly boundaries, all month lengths, leap-year February, quarter/year boundaries, monthly/quarterly due dates, start-on-first, mid-month/mid-quarter starts, mid-period ends, exact-boundary ends, open-ended structures, current-plus-next horizon, custom cadence, and invalid inputs;
- one obligation per eligible period, idempotent retries, differing existing amounts, existing waived/cancelled periods, monthly→quarterly and quarterly→monthly overlap reporting, inactive structures, reactivation mid-period, workspace-timezone conversion, and preservation of existing rows;
- two independent concurrent materialization transactions producing one logical insertion per period and one audit event per inserted obligation, with no duplicate audit on retries;
- audit failure rolling back all inserts; safe audit state with no student phone/email/guardian/notes;
- owner/admin/tutor materialization, viewer 403, unauthenticated/demo-token rejection, foreign workspace/structure 404s, forged body fields ignored, and invalid workspace timezone failing with a safe 500;
- direct `dueboard_app` RLS isolation with matching, missing, and foreign workspace context, `NOBYPASSRLS`, non-superuser execution, and cross-workspace visibility denial.

No Alembic migration was added; the existing `fee_obligations` schema, constraints, composite foreign keys, and structured partial unique index are used unchanged. Historical backfill, obligation lifecycle mutations, payments, allocations, reconciliation, workers/schedulers, and Fee Ledger frontend work remain pending.

### Phase 4C fee-structure management API (23 December 2026)

Observed locally:

```text
backend pytest -q                    319 passed, 1 third-party warning
backend Ruff format/lint             passed
backend mypy app                     passed (68 source files)
alembic check                        no drift
```

Phase 4C adds 65 fee-structure API/domain/RLS/concurrency tests covering:

- monthly, quarterly and custom creation, workspace/student listing, active/inactive/all filters, stable ordering, bounded pagination and defensive offset validation;
- strict positive-BIGINT `amount_paise` validation accepting 1 paise and the BIGINT maximum while rejecting zero, negative, float, integral-float, boolean, string and out-of-range values;
- cadence, due-day, ISO calendar date, end-before-start, unknown-field, protected `workspace_id`/`student_id`/`is_active`, and explicit-null rejection for required update fields;
- same-workspace student enforcement for existing, foreign and nonexistent students, plus invalid UUIDs;
- partial updates preserving omitted fields, explicit `end_date` clearing, resulting-complete-structure range validation, no-op audit suppression and preservation of existing obligations;
- idempotent activate/deactivate and exactly-one audit event per real mutation with safe state and no student PII;
- create/update/activate/deactivate audit-failure rollback;
- owner/admin/tutor mutation, viewer read-only, unauthenticated and demo-token rejection, foreign-workspace 404s and forged-body workspace rejection;
- independent concurrent activation/deactivation serialized by row locking to one transition and one audit event;
- direct `dueboard_app` RLS isolation with present, absent and foreign workspace context, `NOBYPASSRLS` verification, and database rejection of a workspace A structure referencing a workspace B student.

No Alembic migration was added; the existing `fee_structures` table, constraints and RLS policies are used unchanged. Obligation materialization remains a separate pending milestone.

### Phase 4A student management API (23 December 2026)

Observed locally:

```text
backend pytest -q                    254 passed, 1 third-party warning
backend Ruff format/lint             passed
backend mypy app                     passed (65 source files)
alembic check                        no drift
scripts/check.sh                     all backend + frontend checks passed
```

Phase 4A adds 35 student API/domain/RLS/concurrency tests covering:

- create/get/update/archive/restore and trimmed optional fields;
- empty/whitespace names; overlong display-name, phone, email, guardian-name and notes values; invalid email/phone; punctuation-only and too-few-digit phones rejected on create and update;
- partial updates preserving omitted fields and explicitly clearing null optional fields;
- unknown-field, `display_name: null`, `status` and `workspace_id` injection rejection;
- active/archived/all filtering, case-insensitive search with literal wildcard handling, stable ordering and bounded pagination;
- owner/admin/tutor mutation and viewer read-only behavior;
- unauthenticated requests, demo-token rejection, cross-workspace reads/writes and forged workspace IDs;
- archive/restore idempotency, row-lock serialization under independent concurrent transactions, and preservation of existing fee structures/obligations;
- exactly-one audit event per mutation, safe field-name metadata only, no phone/email/guardian/notes values, no-op audit suppression, and create/update/archive/restore audit-failure rollback;
- direct RLS isolation as the real `dueboard_app` role with workspace context present, absent, and foreign;
- defensive validation of unrepresentable pagination offsets.

No Alembic migration was added; the existing `students` table and RLS policies are used unchanged. Phase 4B integrates the frontend Students screen against this API.

### Phase 3 execution (23 December 2026)

Observed locally:

```text
Frontend
  npm ci                          passed
  npm run format:check            passed
  npm run lint                    passed
  npm run type-check              passed
  npm run test                    passed: 11 files, 57 tests
  npm run build                   passed (Vite 8.4.5; one >500 kB chunk warning)
  npm run test:e2e                passed: 12 browser tests
Backend (unchanged by Phase 3)
  pytest -q                       159 passed
  ruff / mypy                     passed
  alembic check                  no drift
```

Browser evidence covers desktop shell/navigation, mobile four-destination navigation, More dialog, product route, sign-in/config/auth state, admin read-only members, owner workspace creation/selection, keyboard focus/Escape, and no document-level overflow at 360, 390 and desktop for all seven routes. Screenshots are in `docs/evidence/phase3/`.

The browser tests use a test-only Supabase-compatible session seeded in `localStorage` and a same-origin intercepted identity API because no live Supabase project exists. This is not a production bypass and does not verify live token issuance. The public demo entry remains blocked: no fake data path or RLS bypass was implemented, and the sign-in screen explains the backend dependency.

Update this table and the CI row only with observed command output or CI run links.
