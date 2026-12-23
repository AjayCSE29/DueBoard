# ADR 0019 — Secure public-demo authorization boundary

- **Status:** Proposed for security review
- **Date:** 2026-12-23 (refined)
- **Decision owners:** Engineering / security review
- **Related:** ADR 0014, ADR 0017, ADR 0018
- **Affects:** Phase 3 demo closeout, Phase 5 reconciliation APIs, Phase 7 receipts, Phase 8 security verification, Phase 9 public deployment
- **Implementation status:** Not implemented. This ADR changes no production code, migration, RLS policy, or demo exposure.

## 1. Executive decision

Use a **server-issued opaque demo session token**, bound to a **per-session cloned synthetic workspace**, with a **separate demo authentication path, demo-only API namespace, and additive demo RLS policies**.

This is a **B + C hybrid**:

- **B:** a short-lived server-issued credential with separate verification and explicit demo authorization.
- **C:** a fresh isolated synthetic workspace cloned from an immutable demo template for each session.

The recommended design does **not require a live Supabase project** for the demo path. It requires PostgreSQL and the FastAPI deployment. Normal Supabase-authenticated mode remains separate and still requires a live Supabase project for full verification.

The complete demo journey cannot be delivered by Phase 3 alone. Reconciliation confirmation, allocation, balance mutation, and receipts require Phase 5/7 APIs. This ADR defines only the authorization boundary and lifecycle needed to make the eventual demo safe.

**Do not** use Supabase anonymous auth, a shared mutable demo workspace, a reusable demo password, a browser-held service-role key, an unsigned JWT, a client-supplied demo workspace ID, an RLS bypass, or the migrator role as the clone-function owner.

## 2. Current authorization trace (actual code)

### 2.1 Normal request path

1. The frontend signs in through Supabase Auth and sends its access token as `Authorization: Bearer <token>` (`frontend/src/features/auth/auth-provider.tsx`, `frontend/src/lib/api-client.ts`).
2. `get_current_user` in `backend/app/auth/dependencies.py` requires the Bearer scheme and calls `JWTVerifier`.
3. `JWTVerifier` in `backend/app/auth/jwt.py` verifies the Supabase JWKS with ES256/RS256 only, validates issuer, audience, signature, `exp`, `iat`, `iss`, `aud`, `sub`, and requires `sub` to be a UUID. It returns only `AuthenticatedUser(user_id)`.
4. Identity routes open a transaction and set `app.current_user_id` transaction-locally (`backend/app/db/context.py`). `require_workspace_access` in `backend/app/domain/identity/service.py` queries `workspace_members` for the verified user and requested workspace.
5. It then sets `app.current_workspace_id`, loads the workspace, and **explicitly rejects `workspace.is_demo`** before capability checks.
6. RLS is enabled on every business table. Tenant policies require `workspace_id = app.current_workspace_id()` and membership via `app.is_workspace_member(workspace_id, app.current_user_id())`.
7. The security-definer helpers in migration `0002_identity_schema` require `workspaces.is_demo = false`:
   - `app.is_workspace_member`
   - `app.has_workspace_role`
   - `app.is_workspace_creator`
8. `workspace_members_select_self` excludes demo workspaces. `workspaces_select` uses the membership helper, so demo workspaces are invisible. `workspaces_insert` requires `is_demo = false`.
9. `dueboard_app` is non-owner, `NOBYPASSRLS`, has no schema creation, and has only explicit grants. Since `0003`, it has DELETE only on `workspace_members`, constrained by owner-only RLS.
10. `backend/tests/test_rls.py` proves the synthetic demo user/workspace still sees zero demo rows through `dueboard_app`. `backend/tests/test_identity_api.py` proves `/me/workspaces` hides the demo.

### 2.2 Demo seed

`backend/app/db/seed.py` creates deterministic `demo.v1` data with `is_demo = true`, a synthetic `DEMO_USER_ID`, a hidden owner membership, three synthetic students, fee structures, obligations, one statement import, two imported transactions, and one suggested candidate. It runs with the migration credential, refuses production, and is not request authorization.

### 2.3 Frontend and demo entry

The frontend requires all public configuration at startup (`VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`) and creates a Supabase client/AuthProvider for the whole shell. The sign-in screen explicitly states that demo access is unavailable because no safe boundary exists. There is no demo route, guest session, or bypass.

### 2.4 Missing workflow

There is no reconciliation confirmation, allocation, balance mutation, receipt, or reminder workflow endpoint. The seeded candidate is only `suggested`. Therefore the product's confirm → balance → receipt demo cannot be implemented until Phase 5/7, regardless of demo authorization.

## 3. Phase ownership and acceptance split

The original Phase 3 acceptance criterion “demo works end to end” conflates authorization/isolation with financial workflow completion. Split it:

| Capability | Owner phase | Acceptance |
|---|---|---|
| Demo session issuance, explicit demo authorization, isolated synthetic workspace access, synthetic banner, expiry/revocation | Phase 3 closeout (after this ADR is approved) | Visitor can enter a labelled isolated demo workspace without a Supabase account; no real tenant data is reachable; sessions expire/clean up |
| Statement import preview/commit, reconciliation candidate review/confirmation, allocation/balance update | Phase 5 | Demo can review and confirm one sample match through the normal shared domain service |
| Receipt state and reminder/receipt UI | Phase 7 | Demo can preview a receipt derived only from confirmed state |
| Abuse/security verification and public deployment | Phase 8/9 | Rate limits, cleanup, adversarial tests, public demo enabled |

**Until Phase 5/7 APIs exist, Phase 3 criterion 6 remains incomplete.** Phase 3 must not be marked complete, and the demo must not be enabled publicly. The authorization design can be implemented earlier, but public demo entry stays disabled until the whole workflow is real and tested.

## 4. Refined trust boundaries

```
Visitor browser
  ├─ Normal mode: Supabase session ── Bearer JWT ─┐
  └─ Demo mode: opaque demo token ── X-Demo-Token ─┤
                                                   ▼
                                         FastAPI public edge
                                         ├─ Normal auth: JWKS verifier → AuthenticatedUser
                                         └─ Demo auth: hash token → demo_sessions lookup
                                                   │
                                                   ▼
                                      PostgreSQL (single primary DB)
                                      ├─ dueboard_app (NOBYPASSRLS)
                                      │   ├─ normal tenant context
                                      │   └─ demo context (session/workspace/token hash)
                                      ├─ dueboard_demo_session (NOLOGIN)
                                      │   └─ session/rate functions only
                                      ├─ dueboard_demo_provisioner (NOLOGIN)
                                      │   └─ clone template + insert demo rows only
                                      ├─ dueboard_demo_cleanup (NOLOGIN)
                                      │   └─ expire/revoke/delete demo only
                                      └─ dueboard_migrator (schema/migrations only)
                                                   │
                                                   ▼
                                     demo template (immutable, synthetic)
                                     real tenant tables (inaccessible to demo)
```

Trust boundaries:

- Browser → API: all headers, workspace IDs, roles, and demo tokens are untrusted.
- API → database: API code is trusted to verify tokens and set transaction context, but the runtime role is constrained by privileges and RLS.
- Function owner roles → tables: NOLOGIN roles are used only through fixed `SECURITY DEFINER` functions, with explicit grants and demo-only RLS.
- Cleanup → demo workspaces: cleanup is a separate narrow role; it must never delete real workspaces.
- Normal auth → demo rows: must remain impossible without a demo session; demo auth → real rows: must remain impossible by construction.
- Public demo → payment truth: demo is synthetic only; a confirmation is a real operation on synthetic rows, not a claim about a real bank transaction.

## 5. Refined threat model

### 5.1 Assets

- Real tenant data, financial records, and audit history.
- Demo session credentials, token hashes, session rows, and workspace isolation.
- Database roles and server-only configuration.
- Demo availability and database capacity.
- Public trust in labels (“synthetic, not a real payment”).

### 5.2 Adversaries and failures

- Scripted anonymous abuse: mass session creation, DB capacity exhaustion.
- Token thief: replay of a demo token before expiry.
- Forged context attacker: arbitrary session UUID, workspace UUID, role, or local `set_config` values.
- Cross-tenant attacker: demo session attempting to read another demo or a real workspace; real user attempting to read demo rows.
- Compromised or buggy API code: attempts to use demo functions as a general database interface.
- Compromised proxy headers: spoofed `X-Forwarded-For` to evade IP rate limits.
- Cleanup bug: deleting/affecting a real workspace; orphaned/demo capacity exhaustion.
- Template corruption: v1 template mutated or replaced with non-synthetic data.
- Operator error: enabling demo without cleanup/rate configuration.

### 5.3 Required controls

| Threat | Control |
|---|---|
| Token forgery | 256-bit opaque token; only SHA-256 hash stored; no token claims trusted |
| Token replay | Short TTL, revocable session row, rate limits, synthetic-only scope, HTTPS, no logs/URLs |
| Forged session/workspace context | API derives IDs from token; DB RLS verifies session row + token hash + workspace binding + active/expiry + `is_demo` |
| Cross-tenant read/write | Demo policies require session/workspace/token hash and `is_demo`; normal policies still exclude demo; no client workspace ID |
| Privilege escalation | No demo routes for settings/members; normal JWT routes reject demo credentials; demo token bound to one workspace |
| Service-role leakage | Never in frontend; demo functions run under NOLOGIN roles, not service-role or migrator |
| RLS bypass | `dueboard_app` remains NOBYPASSRLS; NOLOGIN function owners are non-owner and policies restrict them to demo rows |
| Mass issuance | Multi-instance DB-backed rate/capacity with advisory locks; 429/503; active session cap |
| Proxy spoofing | Trust proxy headers only from configured proxy CIDRs; otherwise use peer address; hash IP |
| Cleanup damage | Cleanup function verifies `is_demo` and session binding; separate NOLOGIN role; no real table access |
| Concurrent mutation collisions | Per-session workspace clone; no shared financial rows |
| Audit leakage/tampering | Demo actor, session ID only; no raw token/hash/IP/PII; append-only audit unchanged |
| Template poisoning | Immutable versioned template table/checksum; provisioner can read only template; reseed requires migration/operator |
| AI authority | AI remains read/explain/draft only; no demo AI writes |

## 6. Candidate architectures and comparison

### A. Supabase anonymous auth with demo membership

- Needs live Supabase anonymous sign-in.
- Existing JWT verifier must inspect an anonymous claim; anonymous users must be blocked from real workspace creation.
- RLS needs special demo membership or context.
- Shared demo collides; per-session requires cloning anyway.
- Provider account abuse and lifecycle add complexity.
- **Reject as primary.** It adds an unavailable live dependency and does not solve mutation isolation.

### B. Server-issued short-lived demo credential

- Opaque random token, hash-only storage, session row, dedicated auth dependency/header.
- No Supabase dependency, no JWT confusion, revocable.
- Alone with a shared demo, concurrent visitors conflict.
- **Accept as the credential/authorization layer.**

### C. Per-session isolated demo workspaces

- Each session gets a fresh clone; concurrent visitors independent.
- Needs template, controlled provisioner, cleanup.
- **Accept as the workspace lifecycle layer.**

### D. Shared resettable demo

- Simple, cheap, but concurrent confirmations collide; global reset is a denial-of-service; read-only fails confirmation.
- **Reject.**

### Summary

| Dimension | A anon | B credential | C clone | D shared |
|---|---|---|---|---|
| Live Supabase needed | Yes | No | No | No |
| Separate explicit auth | Partial | Yes | Needs B/A | No |
| Concurrent mutations | Shared | Depends | Isolated | Collide |
| Reset semantics | Hard | Per session | Per session | Global |
| Revocation | Provider | Session row | Session row | N/A |
| Abuse control | Provider/app | App/DB | App/DB | App |
| Meets required journey | Only with C | Only with C | With Phase 5/7 | No |
| Complexity | Medium-high | Medium | High | Low |

**Recommendation: B + C.**

## 7. Recommended design

### 7.1 Frontend configuration independence

Current startup requires all Supabase values for every route. Refine in implementation (not this task):

- **Required in both modes:** `VITE_API_BASE_URL`.
- **Required only for normal authenticated mode:** `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`.
- **Demo mode:** no Supabase client and no AuthProvider requirement. It obtains an opaque token from `POST /api/v1/demo/sessions` and uses a separate demo token strategy.
- `VITE_DEMO_ENTRY_ENABLED` may hide/show the entry link, but it is **not authorization**. The server's `DEMO_ENABLED`, issuance limits, and session checks are authoritative.
- Error states:
  - Missing API URL → configuration required for both modes.
  - Missing/invalid Supabase config → normal sign-in shows configuration required; demo can still operate if API/demo are configured.
  - Demo disabled/unavailable → honest unavailable state; no fake session.
- The API client must support exactly one explicit auth mode per request: normal Bearer JWT or demo `X-Demo-Token`. Never both. Demo mode must not call normal identity/workspace routes.
- Demo token lives in `sessionStorage`, is cleared on exit/expiry, and is never placed in URLs or logs. Normal Supabase sessions remain untouched.
- No mock identity, test token, or client-side authorization bypass is introduced. Browser tests may use test-only harnesses, but production code must use the real server-issued token.

### 7.2 Demo session identity and token

- Token: 256-bit random opaque value generated server-side; return once.
- Storage: `demo_sessions.token_hash = sha256(raw_token)`, 64 lowercase hex, unique; raw token never stored/logged.
- Session record is the authorization source; the token encodes no workspace, role, or expiry claims.
- API sets transaction-local:
  - `app.current_demo_session_id`
  - `app.current_demo_workspace_id`
  - `app.current_demo_token_hash`
  - `app.current_workspace_id` for demo-scoped policies
- The browser never receives the stored hash, session ID, or workspace ID. It receives only the raw token, expiry, seed version, and static demo label.
- API derives session/workspace from the token; no client-supplied workspace/session/role is accepted.

### 7.3 Least-privilege provisioning role

Do not use `dueboard_migrator` as the clone-function owner. Define separate NOLOGIN roles:

**`dueboard_demo_provisioner`**

- Attributes: `NOLOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`, `NOINHERIT`.
- Owns the fixed clone function (created by the migrator with `OWNER dueboard_demo_provisioner`), but owns no tables.
- Schema access: `USAGE` on `public` and `app`, no `CREATE` on `public`.
- Read:
  - `demo_template_versions` only (immutable synthetic template payload/checksum).
  - No SELECT on real tenant tables.
- Write:
  - `INSERT` on `workspaces` only under a provisioner RLS policy requiring `is_demo = true` and `created_by = DEMO_USER_ID`.
  - `INSERT` on `students`, `fee_structures`, `fee_obligations`, `statement_imports`, `imported_transactions`, `reconciliation_candidates` restricted by provisioner RLS to the transaction's provisioning demo workspace.
  - No INSERT/UPDATE/DELETE on `payment_allocations`, `receipts`, `audit_events`, `outbox_events`, `agent_runs`, `idempotency_keys`, or `workspace_members`.
  - No real-table UPDATE/DELETE.
- RLS interaction:
  - The provisioner is not a table owner and remains subject to RLS.
  - Dedicated `TO dueboard_demo_provisioner` policies require `is_demo = true` and `workspace_id = current_setting('app.demo_provisioning_workspace_id')` for children. The function sets that setting only after creating the demo workspace.
  - `workspaces` insert policy restricts to `is_demo = true` and the synthetic creator.
  - If the function contains a SQL-injection bug, its role still cannot read/write real tenant rows.
- Function ownership/grants:
  - `SECURITY DEFINER`, fixed `search_path = pg_catalog`, fully qualified table names, typed args, no dynamic SQL, no table-name args.
  - `REVOKE ALL ON FUNCTION ... FROM PUBLIC; GRANT EXECUTE ... TO dueboard_app` only. No login, no password, no direct connection, no `SET ROLE` path.
  - The provisioner cannot create/alter/drop objects and cannot grant privileges.
- Template isolation:
  - `demo_template_versions` is a non-tenant, immutable synthetic snapshot (JSONB or typed rows) stored outside real tenant rows, with `version`, checksum, created_at, and a migration-owned writer.
  - Provisioner reads only the approved `demo.v1` template. No SELECT on the hidden live demo workspace or real tenant tables.
- **Why it is not an arbitrary privileged interface:** it cannot log in, owns no tables, has only INSERT/SELECT on demo/template objects, no schema creation, no real-table read/write, no BYPASSRLS, no direct SQL execution surface; only fixed functions with no dynamic SQL. The session and cleanup roles are also NOLOGIN and have no real-tenant grants. A compromised app process can call only these narrow functions, not arbitrary SQL through the provisioner.

**`dueboard_demo_session`** (required)

- NOLOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS, NOINHERIT.
- Owns the fixed session/rate functions: `create_demo_session`, `resolve_demo_session`, `revoke_demo_session`, `is_active_demo_session`.
- SELECT/INSERT/UPDATE only on `demo_sessions` and `demo_issuance_events`; no tenant table access. `demo_sessions` has RLS enabled with a policy only for this NOLOGIN role (or function ownership); `dueboard_app` has no direct session-table grants.
- Function bodies use fixed `search_path`, no dynamic SQL. `REVOKE ALL ... FROM PUBLIC`; `GRANT EXECUTE ... TO dueboard_app` only.

**`dueboard_demo_cleanup`** (required)

- NOLOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS, NOINHERIT.
- Owns `cleanup_demo_sessions`; SELECT/UPDATE/DELETE only on `demo_sessions` and demo-only workspaces (cascades synthetic rows), with explicit demo checks. No real tenant table access. Used by a worker/CLI, never by the public API.
- Function is not callable by `dueboard_app`; a dedicated worker/CLI credential executes it.

**`dueboard_app`**

- Remains non-owner and `NOBYPASSRLS`; no direct session-table access if functions suffice; executes only approved demo functions; normal tenant policies unchanged.

### 7.4 Demo context integrity and RLS

Proposed helper:

```sql
app.is_active_demo_session(
  p_session_id uuid,
  p_workspace_id uuid,
  p_token_hash text
) RETURNS boolean
```

It is `SECURITY DEFINER`, fixed search path, and checks:

1. session row exists for `p_session_id`;
2. `token_hash = p_token_hash` (stored hash, not raw token);
3. `status = 'active'`;
4. `expires_at > now()`;
5. `workspace_id = p_workspace_id`;
6. bound workspace `is_demo = true`.

Demo policies compare both settings and call this helper. A forged `set_config` is rejected because:

- arbitrary session UUID → no row;
- arbitrary workspace UUID → no matching session/workspace;
- valid session with wrong workspace → workspace mismatch;
- expired/revoked → status/time check fails;
- missing/wrong token hash → hash mismatch;
- session A + B workspace → workspace mismatch;
- demo workspace + real workspace → `is_demo = false`/workspace mismatch.

RLS demo policies are additive; existing normal policies and demo exclusions are unchanged. Demo policies apply to the demo workspace tables needed by the flow (workspace read, students, fees, imports, transactions, candidates, allocations/receipts when Phase 5/7, audit/outbox/idempotency as required). The demo workspace has no normal member and no member-management routes. Normal users cannot see demo rows; demo cannot see normal rows.

**API vs RLS distinction:**

- API authorization verifies the raw token, enforces which route/auth mode is allowed, derives IDs, and sets context.
- RLS independently verifies that the settings correspond to a real active session, token hash, demo workspace, and demo data. It cannot prove that a request came through the trusted API or that the browser possessed the token; a caller with `dueboard_app` DB credentials and all context values could forge a valid-looking transaction. The app DB credential is a server-only secret and must never be available to browsers or untrusted code.
- RLS is defense in depth, not a replacement for API token verification.

`SET LOCAL` is transaction-scoped; the connection pool cannot retain demo context. On commit/rollback, settings disappear.

### 7.5 Issuance, rate limits, and concurrency

- `POST /api/v1/demo/sessions` is public but rate-limited and capacity-limited.
- Multi-instance DB-backed enforcement:
  - A global PostgreSQL advisory transaction lock serializes issuance/capacity checks (`pg_advisory_xact_lock` with a fixed key) or locks a singleton capacity row.
  - Inside the lock: count active sessions (`status='active' AND expires_at>now()`), check global cap, upsert a per-IP bucket, check per-IP window, clone, insert session. Commit all or roll back.
  - Unique `token_hash` and unique session/workspace IDs protect races.
- Per-IP:
  - Never trust raw `X-Forwarded-For`. Use `request.client.host` unless the peer address is in an explicit `DEMO_TRUSTED_PROXY_CIDRS` allow-list; then parse the documented proxy chain from the trusted side, never take an arbitrary client-supplied value. If proxy configuration is absent/ambiguous, use peer address and rely on global capacity.
  - Store only `HMAC-SHA256(client_ip, DEMO_IP_HASH_SECRET)`; raw IP is never stored or logged.
- Config examples: max 5 sessions per 15 minutes per IP; 50 active global; 500/day global; 30-minute hard TTL; 429 with `Retry-After`, no workspace created.
- Clone + session insert in one transaction; failure leaves no partial workspace/session. Raw token is returned only after commit.
- Cleanup:
  - Separate maintenance role/worker/CLI acquires rows with `FOR UPDATE SKIP LOCKED` in batches.
  - Mark expired/revoked, attempt workspace deletion; count only active/unexpired sessions for capacity, so cleanup backlog does not permanently block issuance, but storage alerts/cap.
  - Retry with attempts/last_error/next_attempt; alert on backlog; operator CLI to force cleanup. Never global reset; only session-bound `is_demo` workspaces.
  - If cleanup fails, demo can be disabled (`DEMO_ENABLED=false`) and new sessions rejected while cleanup recovers.
  - Multiple API instances share the same DB locks/counters; if the DB is unavailable, issuance fails closed (503).

### 7.6 Session lifecycle and response

`POST /api/v1/demo/sessions` response should include only:

```json
{
  "token": "<opaque 256-bit token>",
  "token_type": "demo",
  "expires_at": "2026-...",
  "seed_version": "demo.v1",
  "label": "Synthetic demo — not real data"
}
```

- **Do not return `session_id` or `workspace_id`.** The server derives both from the token; the browser has no reason to receive them and cannot use them for authorization. This reduces client tampering/confusion and keeps demo routes free of workspace IDs.
- Token expiry is hard; no silent refresh. On 401 `demo_session_expired`, the frontend clears `sessionStorage` and offers a new demo session. No refresh token.
- `DELETE /api/v1/demo/session` (demo token) revokes the session; cleanup removes data.
- `POST /api/v1/demo/session/reset` (optional) revokes/replaces the current session and returns a new token; it never resets all demo sessions.
- `DEMO_ENABLED=false` → new issuance 503 `demo_unavailable`; existing demo routes can return 503 and cleanup continues. No static/fake fallback.
- Cleanup ownership: `dueboard_demo_cleanup` worker/CLI; the public API does not delete workspaces.
- Session creation is not a real authenticated user; no Supabase account or real student data.

### 7.7 Actor, audit, and data labeling

- Add `actor_type = 'demo'` to the audit model/migration (or equivalent explicit demo actor record).
- Demo audit events use `actor_user_id = NULL`, `actor_type = 'demo'`, and `demo_session_id` in safe metadata.
- Never store raw token, token hash, IP, PII, or statement text in audit/log output.
- Demo UI must show a persistent `Synthetic demo data — not a real payment` banner on every demo screen and receipt preview. No claim of real delivery/reconciliation beyond the synthetic operation.
- Demo receipt/confirmation labels must state synthetic status.

## 8. Required schema/API/config changes (future implementation)

### Schema (new migration; do not edit 0001–0003)

- `demo_template_versions` (version, checksum, synthetic payload, created_at; immutable, migration/operator writes).
- `demo_sessions` (id, token_hash unique, workspace_id unique FK, seed_version, status, created_at, expires_at, last_seen_at, revoked_at, created_ip_hash, cleanup attempts/last_error).
- `demo_issuance_events`/rate buckets (hashed IP, window, count; short retention).
- Actor type `demo`.
- Functions: `create_demo_session`, `resolve_demo_session`, `revoke_demo_session`, `cleanup_demo_sessions`, `is_active_demo_session`; security-definer, fixed search paths, no dynamic SQL.
- NOLOGIN roles and grants described above.
- Demo RLS policies on relevant tables; workspace demo select; no demo member/settings access.
- Indexes on token_hash, workspace_id, (status,expires_at), created_ip_hash+created_at.
- Reversible migration.

### API

- `POST /api/v1/demo/sessions` — public, rate-limited, token response above.
- `GET /api/v1/demo/session` — optional expiry/label only; no IDs.
- `DELETE /api/v1/demo/session` — revoke.
- `POST /api/v1/demo/session/reset` — rotate session/workspace.
- `/api/v1/demo/...` read/confirm endpoints reusing normal domain services with `actor_type=demo`; no demo member/settings routes.
- Separate `X-Demo-Token` dependency; normal `Authorization` rejected on demo routes; demo token rejected on normal routes.
- Consistent 401 for bad/expired/revoked tokens; 403 for cross-workspace; 429 for rate/capacity; 503 for disabled/provider issues; no raw DB errors.

### Configuration

- `DEMO_ENABLED=false` default.
- `DEMO_TOKEN_TTL_SECONDS` (default 1800, hard max).
- `DEMO_MAX_ACTIVE_SESSIONS`, `DEMO_ISSUE_RATE_PER_WINDOW`, `DEMO_ISSUE_WINDOW_SECONDS`, `DEMO_DAILY_LIMIT`.
- `DEMO_IP_HASH_SECRET` server-only if IP limits enabled.
- `DEMO_TRUSTED_PROXY_CIDRS` explicit list; empty means use peer address only.
- `DEMO_CLEANUP_INTERVAL`, cleanup owner/role, alerts.
- No Supabase anon key requirement for demo; no service-role key anywhere in the browser.
- CORS allow `X-Demo-Token`; no cookies/credentials.

## 9. Failure modes and recovery

| Failure | Behavior |
|---|---|
| Demo disabled | 503 `demo_unavailable`; frontend honest unavailable state; no fake data |
| Missing API config | Configuration screen for demo and normal modes |
| Missing Supabase config | Normal sign-in configuration screen; demo may still work via API |
| Invalid/expired/revoked token | 401; clear sessionStorage; offer new demo session |
| Forgotten/mismatched context | RLS denies; no rows or policy violation; API 401/404/403 |
| Session A tries session B or real tenant | RLS/API deny; no cross-workspace rows |
| Clone failure/rollback | No session/workspace/partial rows; safe error; no token returned |
| Rate/capacity exceeded | 429 with retry, no workspace; global cap |
| Cleanup failure/backlog | Expired sessions stop counting; storage alerts; CLI/worker retry; disable demo if needed |
| Template missing/checksum mismatch | 503; no demo; operator reseeds via migration/approved tooling |
| Proxy config missing | Use peer IP; never trust arbitrary XFF; global cap still applies |
| DB unavailable | Demo fails closed; no fake fallback |
| Normal Supabase outage | Demo can remain available; normal sign-in degraded |
| Migration/rollback issue | Disable demo, roll back migration; real tenant data untouched |

## 10. Test strategy

### Unit/mocked

- Token generation/hash-only storage, uniqueness, no raw token in logs/response beyond issuance.
- Session resolution valid/expired/revoked/unknown.
- Normal Bearer on demo route; demo token on normal route; both headers; missing headers.
- Frontend config split: demo works without Supabase config; normal mode requires it; missing API fails both; no fake login.
- sessionStorage lifecycle; demo banner; demo disabled state.
- Rate/capacity response and clock boundaries.

### Database/RLS as `dueboard_app` and NOLOGIN roles

- Demo policies work only with active session ID + workspace ID + matching token hash; reject:
  - arbitrary session UUID;
  - arbitrary workspace UUID;
  - valid session ID + wrong workspace;
  - expired session;
  - revoked session;
  - missing/wrong token hash;
  - session A + session B workspace;
  - demo context + real tenant workspace.
- Normal tenant cannot read demo; demo cannot read real/template/other sessions.
- Direct app-role settings without token proof deny.
- Template/provisioner scope: provisioner cannot read real tenant tables; cannot update/delete; cannot insert non-demo workspace; no PUBLIC execute; no login.
- Clone atomicity and remapped IDs; all rows demo-bound.
- Cleanup deletes only expired/revoked demo workspaces; real workspace untouched; retry/backlog behavior.
- Audit demo actor and no token/hash/PII.
- Platform introspection: app NOBYPASSRLS; provisioner/session/cleanup NOLOGIN/NONBYPASSRLS; no table ownership.

### API/concurrency

- Concurrent issuance never exceeds global/per-IP caps using multiple workers.
- Trusted proxy behavior: spoofed XFF ignored from untrusted peer; configured proxy chain handled.
- Clone rollback leaves no partial session/workspace.
- Demo routes reject client workspace IDs; normal routes reject demo tokens.
- Confirmation (Phase 5) is atomic/idempotent and only changes synthetic demo rows.
- Cleanup retry/recovery and capacity.

### Browser/E2E

- Demo entry works when normal Supabase config is absent but API/demo configured.
- Persistent synthetic banner; no real tenant data; no fabricated totals; no claim of real payment.
- 360/390/desktop layout; token in sessionStorage; expiry/exit; reset creates a new session.
- Full confirmation/balance/receipt after Phase 5/7.
- Because demo does not use Supabase, E2E can use a real local API + PostgreSQL while normal-auth E2E keeps its mocked/profile harness.

## 11. Implementation sequence and complexity

1. **Security review of this ADR and threat model** (required before code).
2. **Migration:** demo template, demo sessions/rate events, actor type, NOLOGIN roles, fixed functions, demo-only RLS policies, grants/revokes, indexes, reversible tests.
3. **Backend:** token/hash/session service, demo auth dependency, demo-only routes, trusted proxy/rate/capacity, cleanup CLI/worker, audit, tests.
4. **Frontend:** independent config gating, demo entry, demo token mode, sessionStorage, banner/exit/reset, unit/E2E.
5. **Phase 5/7 integration:** shared reconciliation confirm/allocation/receipt services with demo actor; no parallel financial workflow.
6. **Phase 8/9:** adversarial security suite, abuse/load testing, cleanup monitoring, public enablement.

Estimated effort: **8–12 engineer-days** plus security review and Phase 5/7 dependencies. The highest-risk areas are the NOLOGIN provisioner function, token-hash-bound RLS, and multi-instance issuance/cleanup.

## 12. Explicit limitations and remaining risks

- This ADR is a **proposal**. No demo route, token, RLS policy, migration, or frontend path is implemented or exposed.
- No complete demo can be delivered before Phase 5 confirmation/allocation and Phase 7 receipt APIs exist. Phase 3 remains in progress and its end-to-end demo criterion remains unmet.
- Normal Supabase/JWKS verification remains unverified live; the demo recommendation intentionally avoids that dependency but does not solve normal-auth verification.
- Opaque bearer tokens are replayable until expiry; TTL, revocation, synthetic-only scope, and rate limits reduce but do not eliminate this. HTTPS and no token logging are mandatory.
- A caller with the server-only `dueboard_app` DB credential and a valid token hash could forge RLS context; RLS cannot prove API origin. The app DB credential must remain server-only and uncompromised.
- A bug in a SECURITY DEFINER function or a permissions mistake could expose demo/session operations; least-privilege roles, fixed SQL, and adversarial tests are required before approval.
- Per-session cloning consumes DB rows; cleanup is an operational dependency. The demo must not be enabled without a working cleanup job and capacity alerts.
- Proxy IP handling must be configured correctly; spoofed headers otherwise defeat per-IP limits, though global caps remain.
- No formal penetration test, live abuse test, or load test has been performed. These are required before public launch.
- Browser tests for the demo cannot use a live Supabase project and are not yet implemented; the design can be tested against local PostgreSQL/API once built.
- If any assumption fails, keep `DEMO_ENABLED=false`; do not fall back to a shared or privileged demo.

## 13. Recommendation summary

Adopt **B + C** only after security review:

- opaque, short-lived, revocable demo token; hash-only storage;
- per-session synthetic workspace cloned by a dedicated NOLOGIN provisioner;
- separate demo auth/API, token-hash-bound demo RLS, and additive demo policies;
- multi-instance DB-backed rate/capacity and trusted-proxy handling;
- dedicated cleanup role/worker and no global reset;
- explicit Phase 3 authorization criterion and separate Phase 5/7 end-to-end criteria.

This is safer than Supabase anonymous auth (removes an unavailable provider dependency and anonymous-account abuse), safer than a shared demo (eliminates concurrent financial collisions and global resets), and preserves the existing tenant isolation and financial truth boundaries. It does not require a live Supabase project for the demo, but the full demo journey remains blocked until Phase 5/7.
