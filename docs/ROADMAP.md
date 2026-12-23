# DueBoard — Roadmap

**Version:** 0.2
**Last updated:** 23 December 2026
**Rule:** Status changes only after the acceptance criteria are met by working code and observed checks. A feature is not “done” because it is planned or scaffolded.

## Status summary

| Phase | Name | Status | Depends on |
|---|---|---|---|
| 0 | Re-scaffold the project plan | **Complete** (documentation) | — |
| 1 | Engineering foundation | **Complete** | Phase 0 |
| 2 | Database and identity | Not started | Phase 1 |
| 3 | Frontend | Not started | Phase 1, Phase 2 API |
| 4 | Core financial operations | Not started | Phase 2, Phase 3 shell |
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
- CI passed on the `phase-1/engineering-foundation` branch and pull request: [run 51291841368](https://github.com/AjayCSE29/DueBoard/actions/runs/51291841368). The workflow was subsequently updated to current action majors; the final branch run must remain green before merge.

## Phase 2 — Database and identity

**Goal:** Workspace-scoped, authenticated, tenant-isolated persistence.

### Work

- Alembic baseline: workspaces, memberships, students, fee structures, obligations, imports, transactions, candidates, allocations, receipts, reminders, audit, outbox, agent runs, idempotency.
- Constraints, indexes, and RLS policies from `DATA_MODEL.md`.
- Supabase JWT verification via JWKS in the API; membership resolution and role capabilities.
- Request-scoped `SET LOCAL` context and a non-bypass app role.
- Demo workspace seed (synthetic, versioned, resettable, labelled).
- Audit helper and outbox helper.

### Acceptance criteria

1. Migrations apply cleanly to an empty database and downgrade one revision where practical.
2. Two workspaces are seeded; API and RLS isolation tests pass for each resource type implemented so far.
3. Token verification rejects wrong issuer/audience/signature/expiry/algorithm.
4. A client-provided workspace ID cannot override membership.
5. Demo data is synthetic and visibly labelled; demo does not touch real workspaces.
6. RLS is enabled on every workspace-scoped table, verified by introspection.
7. Service-role key is not used for request-scoped authorization.

## Phase 3 — Frontend

**Goal:** The design system and navigable application shell, wired to real endpoints as they land.

### Work

- Design tokens and components: buttons, inputs, tables, badges, dialogs, empty/error states.
- Desktop and mobile navigation exactly as specified in `AGENTS.md`.
- Overview dashboard with real server-derived totals.
- Students, Fee Ledger, Reconciliation, Reminders, Reports, Settings route shells.
- Responsive behavior at 360px, 390px, and desktop; keyboard and focus behavior.
- Demo banner and demo entry flow.

### Acceptance criteria

1. Navigation works on desktop and mobile; “More” contains Fee Ledger, Reminders, Reports, Settings.
2. No horizontal overflow at 360px/390px on core tables and forms.
3. Money and status formatting is centralized and tested.
4. Loading, empty, error, and success states exist for each data view.
5. Primary flows are keyboard operable with visible focus.
6. Demo is unmistakably labelled synthetic.
7. Visual direction matches the palette and restraint in `AGENTS.md`; no gradients/glassmorphism or generic AI-dashboard styling.
8. Screens are exercised in a real browser, not only unit tests.

## Phase 4 — Core financial operations

**Goal:** Students, fees, obligations, payments, balances, and audit — correct and tested.

### Work

- Student CRUD and archive.
- Fee structures and obligation materialization.
- Obligation listing/filtering, waiver/cancel with audit.
- Manual payment recording path with `origin = manual`, producing the same allocation/audit/outbox semantics as a confirmed statement match and never labelled as bank-verified.
- Derived outstanding/paid/overdue calculations and reporting queries.
- Audit event listing and filtering.
- Frontend screens for the above.

### Acceptance criteria

1. Boundary tests for 0, 1 paise, exact balance, partial, over-allocation, negative, and large values pass.
2. Obligation status is derived from posted allocations; no client can set it directly.
3. Every financial mutation appends an audit event in the same transaction.
4. Waiver/cancel/reversal append history; nothing is silently rewritten.
5. Cross-workspace access is denied with tests.
6. UI totals match server-derived values on seeded data.
7. No floats appear in storage, schemas, or authoritative arithmetic.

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
| GitHub Actions enabled | Phase 1 | Repo exists; workflows not created |
| Supabase project (URL, anon key, JWKS, DB URLs) | Phase 2 | Not provisioned |
| Supabase service-role key (server only) | Phase 2 seeding/migrations/storage | Not configured |
| Private storage bucket | Phase 5 | Not provisioned |
| Vercel project | Phase 9 | Not linked |
| Railway project (API + worker) | Phase 9 | Not linked |
| Token Factory API key + model | Phase 6 | Key present in local agent config; **must be moved to server secret store, never committed** |
| Demo seed data | Phase 2 | Not created |

## Open uncertainties

1. Partial-payment confirmation semantics: the model supports allocation amounts, but MVP UX may require full or explicit partial allocation. Decide in Phase 4/5 with tests.
2. Bank CSV format coverage: start with a documented generic column mapping; do not claim universal bank support.
3. Supabase plan/database version and pooling behavior; confirm when provisioned.
4. Railway runtime limits and worker scaling; confirm before Phase 9.
5. Whether audit hash chaining is P1 or promoted earlier; append-only audit remains P0.
6. Real tutor validation of the reconciliation pain point is still a hypothesis.

## Definition of done for the MVP

A tutor can use synthetic or authorized data to import fee records, import a statement, review evidence-backed suggestions, confirm a match, see the correct outstanding balance, issue a receipt, and prepare a reminder — without AI making a financial decision and without relying on homelab services.
