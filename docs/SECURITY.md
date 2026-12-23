# DueBoard — Security and Privacy

**Version:** 0.1 (Phase 0)
**Status:** Security requirements and target controls. No control is implemented until its roadmap phase is complete and tested.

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

- **Anonymous visitor:** may access the public landing page and synthetic demo.
- **Authenticated user:** verified via Supabase Auth; authorized only through workspace membership.
- **Workspace member roles:** owner, admin, tutor, viewer, capability-checked server-side.
- **API service:** trusted to enforce authorization; holds DB and provider credentials.
- **Worker:** trusted for outbox processing with a narrow DB role.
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

## 5. Authentication

- Supabase Auth is the identity provider. The frontend signs in with Supabase JS and sends the access token as `Authorization: Bearer <token>` to the API.
- The API verifies tokens **server-side**:
  - signature against Supabase JWKS (cached with refresh);
  - `iss` equals the configured project issuer;
  - `aud` equals the configured audience (`authenticated`);
  - `exp`/`nbf` with small clock skew;
  - algorithm allow-list (asymmetric algorithms only, e.g. ES256/RS256 as published);
  - reject `alg: none`, symmetric confusion, unknown `kid`.
- Do not decode-and-trust. Do not trust client-supplied `user_id`, email, or role claims beyond the verified `sub`.
- The service-role key is never used to authenticate users.

## 6. Authorization and tenant isolation

- Every request resolves the user from the verified token, then loads **workspace membership from the database**.
- Workspace IDs in paths are treated as requests and validated against membership. Workspace IDs in headers/bodies do not grant access.
- Capability checks are explicit per endpoint (`viewer` cannot confirm; `tutor` can reconcile; only `owner` manages members).
- API authorization is authoritative. RLS is defense in depth.
- Request transactions run as `dueboard_app` (`NOBYPASSRLS`) with `SET LOCAL app.current_user_id` and `app.current_workspace_id`; RLS policies enforce the same predicate.
- Worker and migration roles are separate and least-privilege.
- Isolation tests cover read, write, confirm, import, export, and file access across two workspaces.

## 7. Financial safety controls

- Only authorized humans confirm or reject reconciliation candidates.
- Confirmation is atomic: allocation + obligation update + audit + outbox in one transaction.
- Unique allocation per transaction; over-allocation prevented with row locks and derived sums.
- Idempotency keys on confirmations and import commits; duplicate requests return the original outcome.
- Suggestion generation cannot mutate financial state.
- Receipts only from confirmed allocations; corrections append new records.
- No endpoint accepts a client-computed balance or status as authoritative.
- Reversals are new records and audited.

## 8. Secrets management

- Server secrets live in Railway/Vercel/Supabase secret stores or local `.env` (ignored).
- Frontend environment variables are public; only `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_BASE_URL`, and demo flags are allowed. Never `VITE_*` service-role or AI keys.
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

## 16. Known gaps and deferred work

- No WAF or dedicated DDoS protection beyond platform defaults in the MVP.
- No MFA enforcement beyond what Supabase Auth provides and is configured to require.
- No formal penetration test is claimed; document any manual review performed.
- PQC audit checkpoints are a Phase 10 experiment and do not make the application “quantum-safe.”
- Backup/restore and retention policies must be implemented and tested before real production data.
- Rate limiting may initially rely on platform capabilities; application-level limits are added where platform controls are insufficient.

Do not claim a control exists until it is implemented and its test is observed passing.
