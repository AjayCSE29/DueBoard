# DueBoard — Security and Privacy

**Version:** 1.0 (Phase 4H)
**Status:** Backend authentication/RLS/audit controls, the isolated demo session boundary, the frontend normal/demo mode split, the workspace-scoped student management API, the recurring fee-structure management API, fee-obligation materialization, read-only obligation ledger APIs, obligation waiver/cancellation, and manual payment recording are implemented and tested. Student, fee-structure, materialization, lifecycle, and manual-payment mutations are capability-gated, RLS-backed, and audited without student contact/guardian/note values. The demo remains disabled by default. Live Supabase JWKS and browser sign-in verification remain unavailable because no project credentials exist. Demo business-data APIs and other financial workflows remain later phases.

## 1. Security objectives

1. **Tenant isolation:** a member of workspace A can never read or mutate workspace B records.
2. **Financial integrity:** only an authorized human can change payment state; every mutation is auditable, atomic, and idempotent.
3. **Credential safety:** Supabase service-role keys and AI provider keys never reach the browser, logs, commits, or docs.
4. **Data minimization:** statement contents, phone numbers, and student PII are not logged or sent to AI unnecessarily.
5. **Untrusted input:** uploaded files and CSV cells are hostile by default.
6. **Honest claims:** the system never represents a suggestion, link open, or synthetic record as a confirmed payment or delivered message.

## 2. Assets

| Asset | Sensitivity | Notes |
|---|---|---|
| Supabase service-role key | Critical | Full database/storage access; server/CI only |
| DeepSeek provider key | High | Cost and data exposure; server only |
| User access tokens | High | Short-lived; verified server-side |
| Student PII (names, phone, email) | High | Minimize, restrict, never log |
| Statement contents and references | High | Financial evidence; untrusted and private |
| Fee/payment/obligation records | High | Integrity and confidentiality |
| Audit history | High | Tamper evidence and accountability |
| Uploaded files | High | Private storage, strict limits |
| Signing/checkpoint keys (future) | Critical | Phase 10 only; separate key management |

## 3. Trust boundaries and actors

- **Anonymous visitor:** may access the public landing page. A synthetic demo session is available only when `DEMO_ENABLED` and `VITE_DEMO_ENTRY_ENABLED` are explicitly enabled; demo rows remain hidden from ordinary app-role access.
- **Authenticated user:** verified via Supabase Auth; authorized only through workspace membership.
- **Workspace member roles:** owner, admin, tutor, viewer, capability-checked server-side.
- **API service:** trusted to enforce authorization; holds DB and provider credentials.
- **Demo visitor:** has an opaque demo token and one isolated synthetic workspace; not a normal authenticated user.
- **Worker (future):** will process the outbox with a narrow DB role; the cleanup CLI is separate and unscheduled.
- **External providers:** Supabase, DeepSeek, hosting platforms; untrusted for correctness and availability.
- **Hostile input:** CSV cells, filenames, free text, model output, JWTs from unknown issuers.

## 4. Threat model (STRIDE-oriented)

| Threat | Example | Primary controls | Phase |
|---|---|---|---|
| Spoofing | Forged JWT, wrong issuer/audience, `alg: none` | JWKS signature verify, issuer/audience/expiry checks, algorithm allow-list, TLS | 2 |
| Tampering | Client changes amount/status/workspace ID; replayed confirmation | Server-derived authority, Pydantic validation, idempotency keys, unique constraints, transactions | 2–5 |
| Repudiation | “I never confirmed that payment” | Append-only audit with actor, timestamp, before/after state | 4–5 |
| Information disclosure | Cross-tenant read; PII in logs; key in bundle | Membership checks, RLS, redaction, secret scanning, public-env discipline | 2–8 |
| Denial of service | Huge CSV, decompression bomb, expensive AI calls | Size/row limits, type checks, rate limits, timeouts, quotas | 5–8 |
| Elevation of privilege | Viewer confirms; user claims owner; AI writes | Role capability checks, no AI write tools, service-layer enforcement | 2, 6 |
| Injection | SQL injection, CSV formula injection, XSS | Parameterized SQLAlchemy, output encoding, export sanitization, CSP | 4–8 |
| Supply chain | Malicious dependency | Pinned lockfiles, reviewed additions, CI audit, minimal dependencies | 1, 8 |
| Data loss | Accidental delete, failed migration | Backups, append-only finance, tested restore, reversible migrations | 2, 8–9 |

## 5. Authentication (implemented)

- Supabase Auth is the identity provider. The frontend sends the access token as `Authorization: Bearer <token>`; the backend never trusts client-supplied user or role claims.
- The API verifies tokens server-side with PyJWT + `cryptography`:
  - signature against the project JWKS, cached with a bounded TTL and refresh lock;
  - `iss` derived from `SUPABASE_URL` (`/auth/v1`) and validated if explicitly configured;
  - `aud` equals `SUPABASE_JWT_AUDIENCE` (`authenticated`);
  - required `exp`, `iat`, `sub`, `iss`, `aud`; `nbf` verified when present; small clock skew;
  - algorithm allow-list **ES256 and RS256 only**;
  - `kid` required; unknown keys trigger at most one bounded JWKS refresh;
  - `sub` must parse as a UUID.
- Rejected: `alg: none`, HS256, unsupported algorithms, malformed tokens, wrong issuer/audience, expired/not-yet-valid tokens, invalid signatures, missing/invalid subjects, and unknown keys.
- Token failures return `401 unauthorized`. JWKS timeout/malformed/unavailable responses return `503 auth_unavailable` without provider details. Endpoints receive only `AuthenticatedUser(user_id)`.
- JWKS requests use a bounded timeout, do not follow redirects, and never target an origin other than the configured project.
- The service-role key is never used to authenticate users or authorize workspace requests.
- The frontend uses only `VITE_SUPABASE_URL` and the public anon key. Missing configuration renders a configuration-required screen; there is no fake login or client-side authorization bypass.
- The frontend never derives a role from a URL/body or stored workspace ID; it uses the role returned by the backend workspace response. Role visibility is convenience only, and the API/RLS remain authoritative.
- No live Supabase project was available. The verifier is covered by generated ES256/RS256 keys and a mocked JWKS; live verification remains an explicit gap.

## 6. Authorization and tenant isolation (implemented)

- Every request resolves the verified user, then loads workspace membership from PostgreSQL. Path workspace IDs are validated; header/body workspace IDs never grant access.
- Role capability matrix: **owner** alone manages workspace settings and memberships. Admin/tutor manage business resources; admin can also read audit and the member list; viewer is read-only. Admin cannot add/remove/promote/demote members or grant owner. API and RLS both enforce owner-only membership mutations.
- API authorization is authoritative. RLS is defense in depth.
- Request transactions run as `dueboard_app` (non-owner, `NOBYPASSRLS`) with transaction-local `app.current_user_id` and `app.current_workspace_id`. Pooled connections cannot retain context.
- All 16 business tables have RLS and workspace-aware policies. Missing/invalid context returns no rows.
- Composite foreign keys prevent cross-workspace parent links. Triggers prevent changing `workspace_id` or immutable workspace identity fields.
- Membership recursion is avoided with a self-membership policy and minimal `SECURITY DEFINER` helpers with fixed `search_path`, no dynamic SQL, and app-only execution.
- Demo workspaces are excluded from every membership/role helper and from the self-membership policy. Demo rows are not reachable through ordinary tenant membership or a client-supplied workspace ID.
- Phase 4A student routes require `VIEW_WORKSPACE` for reads and `MANAGE_STUDENTS` for create/update/archive/restore. Owner/admin/tutor may mutate; viewer is read-only; demo-token authentication is rejected. Foreign-workspace IDs and records return non-enumerating 404s. Audit events store field names/status only, never contact phone/email, guardian details or notes.
- Phase 4C fee-structure routes require `VIEW_WORKSPACE` for reads and `MANAGE_FEES` for create/update/activate/deactivate. Owner/admin/tutor may mutate; viewer is read-only; demo-token authentication is rejected. Student references are resolved inside the authorized workspace and the composite foreign key rejects cross-workspace links. Foreign-workspace fee-structure IDs return a non-enumerating 404. Updates and lifecycle transitions use row locking; audit events store amount paise, cadence, due day, date range, active flag and changed field names only, with no student PII.
- Phase 4E materialization (`POST /api/v1/workspaces/{workspace_id}/fee-structures/{fee_structure_id}/materialize`) requires `MANAGE_FEES`; owner/admin/tutor may trigger it, viewer receives 403, and unauthenticated/demo-token requests are rejected. Foreign workspaces/structures return non-enumerating 404s. The endpoint accepts no client amount, student, due date, period boundary, workspace ID, or `as_of_date`; it derives the local date from the authorized workspace timezone and fails safely on invalid timezone data. It locks the parent fee-structure row, scopes overlap checks to the same structure, snapshots integer paise, relies on the structured partial unique index plus conflict handling for retries, and writes one `fee_obligation.materialized` audit event per inserted obligation with no student PII. Existing, overlapping, inactive, custom, and no-op runs do not append materialization audit events.
- Phase 4F obligation reads (`GET /api/v1/workspaces/{workspace_id}/fee-obligations` and `GET /{obligation_id}`) require `VIEW_WORKSPACE`; owner/admin/tutor/viewer may read, and unauthenticated/demo-token requests are rejected. Foreign workspaces and obligation IDs return non-enumerating 404s; client-supplied workspace IDs query parameters cannot authorize access. Queries filter on the authorized workspace and join the `security_invoker` settlement view to students, so base-table/student RLS remains in force. Responses expose only name/status plus authoritative period, amount, lifecycle, paid, outstanding, and settlement values; phone, email, guardian, and notes are never selected. Activation history is ordered by append-only audit `sequence`, and new activation events capture `clock_timestamp()` after the fee-structure row lock so a lock wait across local midnight cannot corrupt the reactivation boundary.
- Phase 4G obligation lifecycle routes (`POST /fee-obligations/{obligation_id}/waive` and `/cancel`) require `MANAGE_FEES`; owner/admin/tutor may transition, viewer receives 403, and unauthenticated/demo-token requests are rejected. The service locks the obligation row with `SELECT ... FOR UPDATE` and filters by the authorized workspace before evaluating state or posted allocations. Foreign workspaces/obligation IDs return non-enumerating 404s; body/query workspace IDs cannot authorize. Fully paid obligations cannot be waived; posted allocations block cancellation; reversed allocations do not. Each real transition writes one append-only `fee_obligation.waived`/`cancelled` audit event in the same transaction with actor, lifecycle states, and reason. Audit failure rolls back the transition. No payment history is deleted or reversed by these endpoints, and settlement remains view-derived under ADR 0013.
- Phase 4H manual payments (`POST /payments/manual`) require `MANAGE_FEES`; owner/admin/tutor may record, viewer receives 403, and unauthenticated/demo-token requests are rejected. The service locks the obligation row and filters by the authorized workspace before reading `fee_obligation_balances`; foreign workspaces/obligations return non-enumerating 404s. A required `Idempotency-Key` (8–128 chars) is stored on the allocation and in `idempotency_keys`; same key/request replays the stored response, changed body/endpoint conflicts, and expired rows are never recycled. The idempotency record, manual transaction, allocation, audit, and outbox event commit or roll back together. Audit/outbox payloads contain only IDs, origin, and integer amount—no reference text or student PII. Manual records are never labelled bank-verified.
- `audit_events` is append-only for the runtime role: SELECT/INSERT only, no UPDATE/DELETE/TRUNCATE privileges and no update/delete policies.
- Migrations use `dueboard_migrator`; seed/reset also runs as the maintenance role. The service-role key is not used for request-scoped authorization.
- Isolation tests use the actual `dueboard_app` role and cover read, insert, update, delete, context reuse, demo hiding, and all tenant tables.

**Demo authorization database boundary (implemented; public demo disabled):**

- Migration `0004_demo_authorization` implements the ADR 0019 database layer. It does **not** enable a demo route, middleware, frontend entry, token storage, cleanup worker, or public session issuance.
- Roles: `dueboard_demo_session`, `dueboard_demo_provisioner`, and `dueboard_demo_cleanup` are `NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`, own only fixed functions, and own no tables. `dueboard_demo_cleanup_executor` is a separate `LOGIN` role with only cleanup-function EXECUTE and no table privileges. `dueboard_app` has no demo session/template table grants.
- `dueboard_migrator` is a `SET`-only, non-inheriting member of each NOLOGIN owner role solely to assign function ownership during migration. `dueboard_app` and the cleanup executor are not members and cannot `SET ROLE` to those owners. No runtime connection uses a superuser or `BYPASSRLS` role.
- The only clone entrypoint is `app.create_demo_session`; the API cannot execute `app.clone_demo_workspace`. Clone, demo-workspace verification, session insertion, and rate-event insertion share one transaction. Clone or session-insert failure rolls back every record.
- All demo functions are `SECURITY DEFINER` where they need owner privileges, use `search_path = pg_catalog`, fully qualified objects, typed parameters, and no dynamic SQL. PUBLIC has no EXECUTE. Every function is owned by its intended NOLOGIN role.
- `demo_sessions` and the other demo tables have RLS enabled. Demo tenant policies require session ID, workspace ID, and stored token hash to match an active, unexpired session whose workspace is actually `is_demo = true`. Forged context, expiry, revocation, and cross-workspace attempts fail closed. No `demo_sessions` policy queries the session table recursively.
- `demo_template_versions` is immutable after seeding. Demo sessions cannot change token, workspace, seed, creation, expiry, or IP-hash identity fields.
- Cleanup can select/delete only demo workspaces, updates only demo sessions/rate rows, and aborts deletion when a session is not bound to a demo workspace. Real tenant rows remain untouched.
- Role bootstrap is in `infra/postgres/init/01-roles.sh`; roles are cluster-scoped. Downgrade removes demo objects and grants but keeps the roles/membership for a safe re-upgrade. The migration validates role attributes, memberships, function owners, and grant boundaries before use.

**Demo session API and lifecycle (implemented; public demo disabled):**

- `DEMO_ENABLED` defaults to false. When false, every demo endpoint returns `503 demo_unavailable`; missing demo configuration does not affect normal Supabase-authenticated routes.
- Tokens are 256-bit random opaque values returned once. Only SHA-256 hashes are stored. Tokens, hashes, raw IPs, and student data are never logged. Tokens are never placed in URLs.
- Normal bearer authentication and demo `X-Demo-Token` authentication are isolated. Normal routes reject the demo header; demo routes reject any Authorization header. Session/workspace IDs always come from the database, never client input.
- The API sets transaction-local demo session/workspace/token-hash context and `app.current_workspace_id` in the same transaction as resolution. Client-provided IDs cannot grant access.
- Issuance and reset return tokens only after a successful commit. Reset revokes and re-issues in one transaction; if new issuance fails, the old session remains active. Revocation is idempotent and does not enumerate session existence.
- Database limits are authoritative: the API may choose lower values but cannot exceed a 900-second window, 5 issuances per IP/window, 50 active sessions, or 500 daily issuances. TTL is capped at 1800 seconds. PostgreSQL rejects invalid or excessive parameters.
- Client IPs default to `request.client.host`. `X-Forwarded-For` is ignored unless the immediate peer is in an explicit trusted CIDR list; trusted chains are parsed from the trusted end, and malformed/ambiguous chains fail closed. Only HMAC-SHA256 with a server-only `DEMO_IP_HASH_SECRET` is stored.
- The cleanup CLI uses only `DEMO_CLEANUP_DATABASE_URL`, verifies it connected as `dueboard_demo_cleanup_executor`, accepts a bounded batch size, calls only `app.cleanup_demo_sessions`, and reports only a sanitized count. It is not scheduled automatically and never uses the app or migrator URL.
- TTL is based on PostgreSQL transaction time, avoiding application/database clock skew at the 30-minute maximum. Successful issuance/reset responses are non-cacheable (`Cache-Control: no-store`, `Pragma: no-cache`); `429` responses carry a bounded `Retry-After` and the standard safe error envelope.

**Frontend demo session controls (implemented; disabled by default):**

- `DEMO_ENABLED=false` and `VITE_DEMO_ENTRY_ENABLED=false` are the normal defaults. The frontend flag only controls visibility; it is never authorization. Missing API configuration blocks both modes; missing Supabase configuration blocks only normal sign-in.
- Normal Supabase auth and demo auth have an explicit mode discriminator. A demo visitor is not represented as a normal user. The API client attaches exactly one credential header per request and strips conflicting credentials.
- Demo tokens are stored only in `sessionStorage` under `dueboard.demoToken`; no localStorage, cookies, URL parameters, console logs, analytics, or error-reporting payloads include the token. The token is never put into React state or returned by the storage service.
- On reload, the token is not trusted until `GET /api/v1/demo/session` confirms an active session. Only HTTP 401 (invalid, expired, revoked) clears the token. Transient 429/500/503, network, and malformed-response failures retain the token and expose a manual Retry verification action; no replacement session is created automatically. Session/workspace IDs stay server-side.
- Before issuance, the frontend verifies that `sessionStorage` is accessible and can store a 64-character token. If storage is unavailable, issuance fails before creating a backend session. If a post-issuance write still fails, the new token is used for a best-effort server-side revocation and never logged. Entry stores a token only after a successful issuance response. Reset replaces the token only after success. Exit always clears local storage, even when server-side revocation cannot be confirmed, and reports the limitation honestly.
- Demo mode reuses the normal shell but uses a synthetic workspace adapter and shows a persistent `Synthetic demo — not real data` banner. No member data, workspace IDs, financial totals, payment states, or fabricated API success is displayed. Settings exposes a demo-safe notice rather than member administration.

## 7. Financial safety controls

**Implemented schema controls (Phase 2):**

- Unique allocation per transaction; unique receipt per allocation and receipt number per workspace.
- Composite foreign keys keep allocations, receipts, candidates, obligations, and reminders inside one workspace.
- Obligation settlement is derived from posted allocations; no stored settlement status can drift.
- Audit events are append-only for the runtime role; sequence allocation is advisory-locked per workspace.
- Phase 4E adds the first financial mutation endpoint: user-triggered materialization of current-plus-next obligations. It writes only lifecycle `active`, never settlement state, never rewrites existing obligations, and uses the database unique index as the final duplicate guard. Candidate/workflow suggestions and AI still cannot mutate state.
- Phase 4F obligation reads are read-only. Settlement values come only from the `security_invoker` `fee_obligation_balances` view; there is no stored settlement state, Python recalculation, cache, or client-supplied balance. List filters use the view's settlement result.
- Phase 4G lifecycle actions are explicit human decisions, not settlement operations. They lock the obligation row, preserve posted allocations, reject invalid terminal transitions, and append exactly one audit event per real change. Future payment posting must acquire the same obligation row lock and re-check lifecycle state before allocating.
- Phase 4H manual payments post one manual transaction and one allocation only after the same obligation lock and outstanding-balance check. Over-allocation, waived/cancelled, and fully paid cases are rejected before insert. The idempotency lock/row, manual transaction, allocation, audit, and outbox are atomic; no external service is called. Manual origin is explicit and never presented as statement evidence.

**Required in later phases:**

- Only authorized humans confirm or reject reconciliation candidates.
- Confirmation atomicity: allocation + obligation state + audit + outbox in one transaction.
- Row-locked over-allocation checks.
- Idempotency keys on confirmation and import commit endpoints.
- Receipts only from confirmed allocations; reversals append audit records.
- No endpoint accepts a client-computed balance or status.

## 8. Secrets management

- Server secrets live in Railway/Vercel/Supabase secret stores or local `.env` (ignored).
- Frontend environment variables are public; only `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_BASE_URL`, and `VITE_DEMO_ENTRY_ENABLED` are allowed. Never `VITE_*` service-role, database, cleanup, HMAC, or AI keys.
- `.env.example` contains placeholders only. Secret scanning runs in CI.
- Logs, error envelopes, and analytics must not include tokens, keys, prompts, statement text, phone numbers, or transaction references.
- Rotate any suspected-exposed credential immediately; document the event without recording the secret.

## 9. Upload and CSV handling

- Accept only explicitly allowed types (CSV for MVP), enforce maximum bytes and row count, and reject malformed encodings.
- Sanitize filenames; never use client filenames as storage paths. Generate server-side object keys.
- Private storage bucket; access only through authorized, short-lived mechanisms. No public URLs.
- Parse CSVs with a bounded, non-evaluating reader. Never `eval`, execute formulas, or interpret cells as instructions.
- Formula injection protection on export: prefix dangerous leading characters (`=`, `+`, `-`, `@`, tab, CR) for spreadsheet consumers.
- Treat descriptions as untrusted text for display and AI context. Escape on render.
- Limit decompression/expansion if archives are ever supported; MVP does not accept archives.
- Duplicate detection by file checksum and normalized row fingerprints; no silent data loss.

## 10. AI privacy and safety

- Send only the minimum fields required for the task. Never send full statements, phone numbers, emails, or unrelated student records.
- Redact account references and identifiers not needed for the task.
- Provider key stays server-side; the browser calls our API, never the provider directly.
- Strict JSON schemas; reject malformed or out-of-policy output.
- Prompt injection is expected from imported text. System instructions delimit data and forbid following embedded instructions. Model output is treated as untrusted data.
- No agent tool can run SQL, execute code, access the filesystem, or mutate financial state.
- Store `agent_runs` metadata and hashes only, not prompts or raw outputs containing PII.
- Provider outage, timeout, or invalid output must not block manual workflows.
- No embeddings or vector database in the MVP.

## 11. Application and API controls

- Consistent error envelope with `request_id`; no stack traces or internal paths to clients.
- CORS restricted to the configured frontend origin; credentials handled per auth model.
- Rate limits on auth-adjacent, import, AI, and confirmation endpoints (platform or application-level).
- Pagination and maximum page size on list endpoints.
- Security headers: HSTS (deployed), `X-Content-Type-Options`, `Referrer-Policy`, frame protection, and a Content Security Policy compatible with the Vite build.
- Dependency lockfiles committed; CI audits dependencies.
- No debug mode in production; configuration validated at startup.

## 12. Logging and monitoring

- Structured JSON logs: timestamp, level, request ID, route, status, latency, safe error code, workspace ID hash where useful.
- Never log payloads, tokens, prompts, statement rows, account references, phone numbers, or full student records.
- Health endpoints expose liveness/readiness only, with no secrets.
- Alerting (Phase 8+) on error rate, auth failures, outbox backlog, and database connectivity.

## 13. Data retention and privacy

- Retain financial records for the workspace lifetime; deletion is an explicit owner action with documented consequences and audit.
- Original statement uploads: parse and retain only as long as needed for review/audit; do not retain unnecessarily. Retention is documented before production.
- Student PII is limited to what the tutor provides; export/deletion behavior is documented.
- Demo data is synthetic and resettable; it is never commingled with real workspaces.
- Backups are encrypted at rest by the provider; restore is documented and tested (Phase 8–9).

## 14. Deployment security

- HTTPS everywhere. Supabase connection strings use TLS.
- Separate environment secrets for development, CI, and production.
- Migrations run as a dedicated role; the app role cannot alter schema.
- Containers run as non-root where practical; minimal base images; pinned versions.
- CI does not use production secrets or live AI providers for tests.
- Public demo has no dependency on homelab infrastructure.

## 15. Security acceptance tests (must exist and pass)

Phase 2 authorization review added explicit tests for owner-only membership writes, admin read-only member visibility, tutor/viewer denial, forged role/workspace attempts, and owner add/update/promote/remove flows.

1. Token from a different issuer/audience, expired token, tampered signature, and `alg: none` are rejected.
2. A valid user cannot read or mutate a foreign workspace via any route, including confirm/import/export.
3. A client-supplied workspace ID or role cannot override authenticated membership.
4. RLS denies direct queries as `dueboard_app` without the correct local context.
5. Suggestion creation leaves payment and obligation status unchanged.
6. Repeated confirmations with the same and different idempotency keys create one allocation.
7. Concurrent confirmations cannot over-allocate an obligation.
8. Confirmation rollback leaves no allocation, audit, or outbox row.
9. Receipt issuance fails for an unconfirmed candidate.
10. Re-importing the same file creates no new transactions.
11. CSV export neutralizes formula injection.
12. Private uploads cannot be fetched without authorization.
13. Logs and error responses contain no tokens, PII, statement text, or provider prompts.
14. AI malformed output and provider outage do not block manual flows.
15. Demo workspace cannot access or alter real tenant data.

### Phase 2 coverage

- **Passing now:** 1–4, 13 for tested error/log paths, and 15. RLS tests cover every business table, context reuse, audit append-only behavior, and demo hiding.
- **Deferred with their features:** 5–12 and 14. No reconciliation, confirmation, import, export, upload, AI, or reminder workflow exists yet, so those tests cannot be honestly claimed.
- **Partial:** test 2 covers every existing identity route and all tenant tables at the database layer; future financial routes must be added to the same matrix.

## 16. Known gaps and deferred work

- **Live Supabase JWKS verification was not performed.** No live project/credentials existed. Verification is tested with generated keys and mocked JWKS only.
- A Supabase project using only legacy HS256 signing cannot use this JWKS-only path; enable asymmetric signing before production.
- Member management is owner-only via `GET`/`POST`/`PATCH`/`DELETE /workspaces/{id}/members...`; admins can read the list but not mutate it. The service prevents removing or demoting the last owner, but a direct owner-role SQL client is not prevented by the database from orphaning a workspace.
- No rate limiting, WAF, or application-level quotas are implemented yet; platform defaults only.
- No MFA enforcement beyond what Supabase Auth is configured to require.
- No formal penetration test is claimed.
- PQC audit checkpoints are a Phase 10 experiment and do not make the application “quantum-safe.”
- Backup/restore and retention policies must be implemented and tested before real production data.
- `anon`/`authenticated` revocation is conditional on those roles existing; local verification had no such roles.
- Public demo access is disabled by default. [ADR 0019](DECISIONS/0019-demo-authorization-boundary.md) remains **Proposed** pending security review and the Phase 5/7 financial APIs. Phase 3A/3B implement the database/session/cleanup layers; Phase 3C adds the frontend demo mode with sessionStorage-only tokens. There is no scheduled cleanup, demo business-data API, financial workflow, or public enablement. `DEMO_ENABLED` and `VITE_DEMO_ENTRY_ENABLED` remain false by default.
- Demo browser tests use a real local FastAPI/PostgreSQL backend. Normal authenticated browser tests still use a test-only Supabase-compatible session and intercepted identity API; live Supabase issuance remains unverified.
- Playwright browser tests use a test-only Supabase-compatible session and intercepted API because no live Supabase project exists. This is not a production bypass and does not verify live token issuance.

Do not claim a control exists until it is implemented and its test is observed passing.
