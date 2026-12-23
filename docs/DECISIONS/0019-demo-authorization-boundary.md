# ADR 0019 — Secure public-demo authorization boundary

- **Status:** Proposed for review
- **Date:** 2026-12-23
- **Decision owners:** Engineering / security review
- **Related:** ADR 0014, ADR 0017, ADR 0018
- **Affects:** Phase 3 demo closeout, Phase 5 reconciliation APIs, Phase 7 receipts, Phase 9 public demo

## 1. Executive decision

Use a **server-issued, opaque, short-lived demo session credential bound to a per-session synthetic workspace**, with a **separate demo authentication dependency, explicit demo-only API namespace, and additive demo RLS policies**.

This is a **B + C hybrid**:

- **B:** server-issued demo credential with a separate verification path and explicit demo authorization.
- **C:** a fresh isolated synthetic workspace per demo session, cloned from the hidden `demo.v1` template, with lifecycle and cleanup.

Do **not** use Supabase anonymous auth, a shared mutable demo workspace, a service-role request path, or an RLS bypass. Do **not** expose the seeded demo workspace to ordinary tenant membership.

The recommended design does **not require a live Supabase project**. It requires PostgreSQL, the existing FastAPI deployment, and server-only demo configuration. The full confirmation/receipt demo cannot ship in Phase 3 because the backend does not yet implement reconciliation confirmation, allocations, or receipts; that work remains in later phases.

## 2. Current authorization trace (actual code)

### 2.1 Normal request path

1. The frontend signs in through Supabase Auth and sends the resulting access token as `Authorization: Bearer <token>` (`frontend/src/features/auth/auth-provider.tsx`, `frontend/src/lib/api-client.ts`).
2. `get_current_user` in `backend/app/auth/dependencies.py` requires a Bearer scheme, rejects missing tokens with 401, and calls the configured `JWTVerifier`.
3. `JWTVerifier` in `backend/app/auth/jwt.py` verifies the JWKS signature with ES256/RS256 only, validates issuer, audience, signature, `exp`, `iat`, `iss`, `aud`, `sub`, and requires `sub` to be a UUID. It returns only `AuthenticatedUser(user_id)`.
4. Identity endpoints open a transaction with `set_config('app.current_user_id', ..., true)` (`backend/app/db/context.py`). `require_workspace_access` in `backend/app/domain/identity/service.py` queries `workspace_members` for `(workspace_id, user_id)`.
5. If membership exists, it sets `app.current_workspace_id` and loads the workspace. It explicitly rejects `workspace.is_demo` with `workspace_not_found` before capability checks.
6. RLS is enabled on all business tables. Tenant-table policies require `workspace_id = app.current_workspace_id()` and `app.is_workspace_member(workspace_id, app.current_user_id())`.
7. The security-definer helper functions in migration `0002_identity_schema` require `workspaces.is_demo = false`:
   - `app.is_workspace_member`
   - `app.has_workspace_role`
   - `app.is_workspace_creator`
   - `app.is_demo_workspace` exists only to identify demo rows.
8. `workspace_members_select_self` explicitly excludes demo workspaces. `workspaces_select` uses `is_workspace_member`, so demo workspaces are invisible. `workspaces_insert` requires `is_demo = false`.
9. `dueboard_app` is non-owner, `NOBYPASSRLS`, has no schema creation, and has only the explicit table grants from `0002`/`0003`. It has DELETE only on `workspace_members` under owner-only RLS.

### 2.2 Demo seed path

- `backend/app/db/seed.py` creates deterministic `demo.v1` data with `is_demo = true`, a synthetic `DEMO_USER_ID`, a hidden demo owner membership, students, fee structures, obligations, a statement import, two transactions, and one suggested candidate.
- Seed/reset runs with `MIGRATION_DATABASE_URL` (the migrator role), never the request app role, and refuses production.
- `backend/tests/test_rls.py::test_demo_workspace_is_hidden_from_ordinary_membership` proves that even with the synthetic demo user and demo workspace context, `dueboard_app` sees zero demo workspaces/students/obligations.
- `backend/tests/test_identity_api.py::test_demo_workspace_is_not_listed_for_demo_user` proves `/me/workspaces` returns no demo workspace.

### 2.3 Frontend current behavior

- `frontend/src/features/auth/sign-in-page.tsx` states that the demo workspace is not exposed because no safe demo authorization boundary exists.
- There is no demo API route, demo token, guest session, or RLS bypass in the frontend.
- E2E browser tests use a test-only Supabase-compatible session and intercepted API; they do not exercise a public demo path.

### 2.4 Missing workflow dependency

Even if demo access were granted today, the product demo cannot perform the required confirmation:

- There is no reconciliation candidate confirmation endpoint, allocation, receipt, or balance mutation API. Those are Phase 5/7 work.
- The current seed has a suggested candidate only; no allocation or receipt exists.

The authorization boundary can be designed now, but the full demo user journey cannot be honestly completed until those domain APIs exist.

## 3. Threat model and trust boundaries

### 3.1 Assets

- Real tenant data (students, fees, payments, statements, audit history).
- Demo synthetic data and its isolation boundary.
- Demo session credentials and session records.
- Database credentials and server-only configuration.
- Financial invariants and audit history.
- Public API availability and database capacity.

### 3.2 Actors

- Anonymous visitor / demo evaluator.
- Anonymous attacker or scraper.
- Authenticated real-tenant user.
- Demo session holder (the browser that received the token).
- API process (trusted to enforce authorization and set RLS context).
- PostgreSQL roles (`dueboard_app`, migrator/maintenance, cleanup).
- Operators (configuration, revocation, cleanup).
- External AI/provider (not used for demo financial authority).

### 3.3 Trust boundaries

- Browser → API: untrusted token, IP, workspace/role inputs, demo token replay.
- API → PostgreSQL: trusted code but still constrained by a non-bypass role and RLS.
- API → demo template/session functions: controlled, fixed security-definer functions.
- Cleanup/maintenance → demo workspaces: must delete only synthetic demo rows.
- Public demo → real tenant data: must never cross without an ordinary verified membership, which demo routes do not use.

### 3.4 Threats and required controls

| Threat | Example | Control |
|---|---|---|
| Credential forgery | Made-up demo token, modified workspace ID | Opaque 256-bit token; SHA-256 hash lookup; session row active/expiry; token never encodes authorization claims |
| Replay/theft | Copied demo token used elsewhere | Short TTL, revocable session row, rate limits, no real data, session-scoped synthetic workspace, HTTPS, audit metadata without raw tokens |
| Cross-tenant access | Demo token asks for a real workspace | Demo workspace ID comes from the server-side session, not client input; demo-only routes have no client workspace selector; RLS requires demo context and `is_demo = true` |
| Privilege escalation | Demo visitor calls member/settings endpoints | No demo routes for those operations; normal auth routes reject demo tokens; demo-only service actor and capability set |
| Shared-demo interference | Two visitors confirm the same candidate | Per-session cloned workspace, no shared mutable financial state |
| Resource exhaustion | Script requests thousands of demo sessions | Per-IP/global rate limits, active-session cap, max TTL, cleanup, 429 |
| Service-role exposure | Browser obtains privileged DB credential | No service-role key in frontend; demo API uses `dueboard_app` + fixed functions; no browser DB access |
| RLS bypass | Demo path sets `BYPASSRLS` or skips policies | `dueboard_app` remains `NOBYPASSRLS`; additive demo policies are explicit and tested; no bypass |
| Reset damage | Reset deletes real data | Reset/cleanup functions target only the session's `is_demo` workspace and verify ownership/expiry |
| Audit tampering/leak | Demo operations write secrets/PII | Demo actor type; session ID metadata only; no raw token, PII, or statement text |
| Template poisoning | Demo template altered by app role | Template is hidden from app role; clone function validates seed version and source `is_demo = true` |
| Capacity exhaustion | Expired sessions accumulate | Indexed expiry, cleanup job, active cap, alerts |
| AI authority | Demo AI changes balances | AI remains read/explain/draft only; all financial mutations require normal demo confirmation service and audit |

## 4. Candidate architectures

### A. Supabase anonymous authentication with a demo membership path

**Mechanics:** Frontend calls Supabase anonymous sign-in; backend verifies the resulting JWT; backend adds/selects a membership on a shared or per-session demo workspace; RLS policy changes permit demo membership.

**Evaluation**

- Token issuance/verification: existing Supabase JWT path, but needs `is_anonymous` claim handling and anonymous sign-in enabled.
- Identity: anonymous Supabase user; no real PII, but anonymous account abuse is a provider concern.
- RLS: demo membership must be special-cased while ordinary membership remains demo-excluded; anonymous user must not create real workspaces.
- Isolation: shared demo conflicts; per-session demo requires provisioning/cloning anyway.
- Mutations: possible only with per-session isolation and explicit anonymous authorization; shared writes collide.
- Reset/cleanup: Supabase anonymous users plus demo sessions/workspaces both need lifecycle management.
- Abuse: anonymous sign-in/account creation can be scripted; provider rate limits are not sufficient alone.
- Audit: anonymous `sub` is a stable synthetic actor but not a human account; should be labelled demo.
- Live infrastructure: **requires a live Supabase project with anonymous sign-in**, which is unavailable and unverified.
- Complexity: medium-high, with provider coupling and extra claim handling.

**Verdict:** Reject as the primary design. It adds an unavailable live dependency and does not solve shared-demo mutation or lifecycle by itself.

### B. Server-issued short-lived demo credential, separate verification path

**Mechanics:** Public API issues an opaque random token bound to a demo session and workspace; demo routes use a dedicated header/dependency; session lookup and expiry/revocation are server-side; RLS context is explicit.

**Evaluation**

- Token issuance/verification: server-side random token with SHA-256 hash in DB; no JWT algorithm confusion; revocable.
- Identity: `DemoPrincipal(session_id, workspace_id, actor_type=demo)`; no normal user or member row required.
- RLS: needs additive demo policies; normal membership helpers stay demo-excluded.
- Isolation: strong if the token is bound to one workspace and no client workspace ID is accepted.
- Mutations: possible in the bound synthetic workspace only; the demo route/service set is explicit.
- Reset/cleanup: session row status/expiry and workspace lifecycle are straightforward.
- Abuse: needs rate limits/caps; token theft is short-lived and synthetic-only.
- Audit: explicit `demo` actor and session metadata.
- Live infrastructure: **no Supabase live project required**; PostgreSQL and API only.
- Complexity: medium (token/session, demo routes, RLS, cleanup).

**Verdict:** Strong foundation. Alone with a shared demo workspace it still has concurrency/reset problems.

### C. Per-session isolated demo workspaces with controlled lifecycle

**Mechanics:** Each demo session gets a cloned synthetic workspace; no visitor shares mutable financial state.

**Evaluation**

- Identity: cannot stand alone; needs a principal (B or A).
- RLS: each workspace is scoped by a demo session/workspace context.
- Isolation: strongest for mutations and reset; concurrent visitors are independent.
- Mutations: safe within the session; cleanup removes only that synthetic workspace.
- Reset/cleanup: clone per session, expire and delete; capacity controls required.
- Abuse: cloning costs database rows; cap sessions and TTL.
- Audit: per-session synthetic history; cleanup discards it.
- Live infrastructure: no Supabase required.
- Complexity: higher; clone and cleanup require a controlled provisioner function/role.

**Verdict:** Recommended as the workspace lifecycle strategy, combined with B.

### D. Shared read-only or resettable demo workspace

**Mechanics:** One demo workspace; visitors read/mutate it; reset globally.

**Evaluation**

- Simple and cheap.
- Concurrent confirmations collide; one visitor resets another's work.
- Read-only cannot satisfy the required confirmation/balance/receipt journey.
- Global reset is a cross-visitor denial-of-service and confusing.
- Still needs a demo credential/RLS exception.
- Audit and statuses can be corrupted by concurrent visitors.

**Verdict:** Reject for the required demo. A shared read-only gallery might be a separate marketing artifact, not this workflow.

### Comparison summary

| Dimension | A Supabase anon | B Server credential | C Per-session clone | D Shared demo |
|---|---|---|---|---|
| Live Supabase required | **Yes** | No | No | No |
| Explicit separate auth | Partly | **Yes** | Needs B/A | No |
| Cross-tenant safety | Good if scoped | **Strong** | **Strong** | Weak |
| Concurrent mutations | Shared conflict | Depends | **Isolated** | **Collides** |
| Reset isolation | Hard | Per session | **Per session** | Global |
| Abuse control | Provider + app | **App/DB** | **App/DB** | App only |
| Revocation | Provider | **Session row** | **Session row** | N/A |
| Implementation complexity | Medium-high | Medium | High | Low |
| Meets confirmation journey | Only with clones | Only with clones | **With B + Phase 5** | No |

## 5. Recommended design: demo session boundary

### 5.1 Components

1. **Demo session issuance endpoint**
   - `POST /api/v1/demo/sessions` (public, no Supabase token, rate-limited, CSRF-safe header flow).
   - Generates a 256-bit random opaque token, stores only its SHA-256 hex hash, and calls a controlled demo-provisioning function.
   - Returns the raw token once, plus `session_id`, `workspace_id`, `seed_version`, and `expires_at`.
   - Refuses with 503 `demo_unavailable` when `DEMO_ENABLED` is false, 429 when rate/capacity limited, and rolls back cleanly on failure.

2. **Demo authentication dependency**
   - Reads only `X-Demo-Token` for demo routes.
   - Rejects a simultaneous normal `Authorization` header, and normal routes reject the demo header.
   - Hashes the token, resolves the session row with `app.resolve_demo_session`, checks `active` and `expires_at`, and rejects revoked/expired sessions with `401 demo_session_expired`.
   - Opens a transaction, sets `app.current_demo_session_id`, `app.current_demo_workspace_id`, and `app.current_workspace_id` with transaction-local `set_config`.
   - Never sets a client-supplied workspace ID or role.

3. **Demo-only API namespace**
   - `/api/v1/demo/workspace`, `/api/v1/demo/students`, `/api/v1/demo/reconciliation/...`, etc.
   - Delegates to the same domain services as real routes, with a `WorkspaceActor` of `actor_type=demo` and the session-bound workspace.
   - No demo routes for workspace settings, member management, exports, or AI write tools.
   - The future reconciliation confirm endpoint uses the same atomic confirmation service; the demo actor is authorized only inside the demo session workspace.
   - Demo routes cannot access a real workspace; normal routes cannot use demo credentials.

4. **Per-session workspace clone**
   - Reuse the hidden deterministic `demo.v1` workspace as an immutable template.
   - A `SECURITY DEFINER` function owned by the migrator, with fixed `search_path`, no dynamic SQL, typed arguments, and app-only EXECUTE, creates a new `is_demo = true` workspace and copies synthetic students, fee structures, obligations, import metadata, transactions, and the suggested candidate.
   - New workspace/session IDs are generated server-side. No caller-supplied workspace ID, real tenant ID, or demo user role is accepted.
   - All inserts commit in one transaction; a failure leaves no partial session/workspace.
   - The function enforces `seed_version = 'demo.v1'`, bounded expiry, token hash format, and active-session cap.
   - The app role cannot directly insert a demo workspace; the existing `workspaces_insert` policy still requires `is_demo = false`.

5. **Session record**
   - Proposed `demo_sessions` columns:
     - `id UUID PRIMARY KEY`
     - `token_hash TEXT NOT NULL UNIQUE` (64 lowercase hex; raw token never stored)
     - `workspace_id UUID NOT NULL UNIQUE` FK `workspaces` ON DELETE CASCADE
     - `seed_version TEXT NOT NULL`
     - `status TEXT NOT NULL CHECK ('active','expired','revoked')`
     - `created_at`, `expires_at`, `last_seen_at`
     - `created_ip_hash TEXT NULL` (HMAC/salt-hashed, never raw IP)
     - `revoked_at TIMESTAMPTZ NULL`
   - No direct app-role SELECT/INSERT/UPDATE; access through fixed security-definer functions. RLS enabled with no ordinary tenant policy.

6. **Demo RLS context and policies**
   - New helpers:
     - `app.current_demo_session_id()`
     - `app.current_demo_workspace_id()`
     - `app.is_active_demo_session(p_session_id, p_workspace_id)` (security definer, fixed search path; checks session status, expiry, workspace ID, and `workspaces.is_demo = true`)
   - Add additive demo policies on all demo-workspace tables used by the flow:
     - SELECT: `workspace_id = app.current_demo_workspace_id()` and `app.is_active_demo_session(...)`.
     - INSERT/UPDATE: same predicate, limited to the demo service actor/route capability set.
     - Audit and outbox rows: demo insert/select as needed, with `actor_type = 'demo'`.
     - Workspace SELECT: bound demo workspace only; no demo workspace settings update.
     - No access to `workspace_members` or real-tenant membership.
   - Keep every existing tenant/demo exclusion policy unchanged. Demo access must never be achieved by removing `w.is_demo = false` from `is_workspace_member`/`has_workspace_role`.
   - The app role remains non-owner and `NOBYPASSRLS`. The security-definer functions are narrowly scoped and do not return other sessions or real tenant data.

7. **Actor and audit**
   - Add `actor_type = 'demo'` to the audit domain (migration check) or use a dedicated demo actor table/field.
   - Demo audit rows use `actor_user_id = NULL`, `actor_type = 'demo'`, and a `demo_session_id` in safe metadata.
   - Never write raw demo tokens, IPs, real PII, or statement text to audit/logs.
   - Demo session issuance, reset, expiry/revocation, confirmation, and cleanup outcomes are auditable without leaking the token.

8. **Frontend**
   - Add a clearly labelled “Try demo workspace” action only when the backend reports the demo boundary available.
   - Store the opaque token in `sessionStorage`, never `localStorage`, and clear it on exit/expiry/tab close. It is not a Supabase session and cannot be used on normal routes.
   - Extend the API client with an explicit demo-token mode/header; do not mix it with the Bearer JWT provider.
   - Show a persistent `Synthetic demo data — not a real payment` banner and an exit/reset control.
   - Use the same shell, tables, confirmation dialog, balance and receipt components once Phase 5/7 APIs exist.
   - No fake fallback path; if `/demo/sessions` is disabled/unavailable, show the existing honest demo-unavailable state.

## 6. Required schema/API/auth/RLS changes

### Schema (new migration, e.g. `0004_demo_boundary`)

- `demo_sessions` with token hash, workspace binding, status, expiry, revocation, hashed IP, indexes on `token_hash`, `expires_at`, `(status, expires_at)`, and optionally `created_ip_hash + created_at`.
- `demo_issuance_events` (or equivalent) for DB-backed rate windows: hashed IP, outcome, created_at; short retention.
- `actor_type` check extension to include `demo`.
- `app.create_demo_session(...)`, `app.resolve_demo_session(...)`, `app.revoke_demo_session(...)`, `app.cleanup_demo_sessions(...)`, `app.is_active_demo_session(...)` security-definer functions with fixed search paths and no dynamic SQL.
- Explicit grants: app EXECUTE only on session/functions required; no `BYPASSRLS`.
- Demo RLS policies on relevant tables. Workspaces/tenant policies otherwise unchanged.
- Reversible migration and tests.

### API

- `POST /api/v1/demo/sessions` — public, rate-limited, returns token once.
- `GET /api/v1/demo/session` — optional session/expiry info using demo token.
- `DELETE /api/v1/demo/session` — self-revoke/exit.
- `POST /api/v1/demo/session/reset` — optional; create a fresh synthetic workspace or return a new token; no global reset.
- Demo-scoped read/confirm endpoints under `/api/v1/demo/...` using the same services as real routes.
- No demo endpoint for members/settings/workspace creation.
- Separate auth dependency; normal `get_current_user` rejects demo credentials; demo dependency rejects normal Bearer tokens.

### Configuration/secrets

- `DEMO_ENABLED=false` by default; explicit enablement for the public environment.
- `DEMO_TOKEN_TTL_SECONDS` (e.g. 1800; hard max), `DEMO_MAX_ACTIVE_SESSIONS`, `DEMO_ISSUE_RATE_PER_WINDOW`, `DEMO_ISSUE_WINDOW_SECONDS`.
- `DEMO_IP_HASH_SECRET` server-only if IP-based rate limiting is used; never in Vite bundles.
- `DEMO_CLEANUP_ENABLED`/interval and cleanup credentials/role.
- No Supabase service-role key; no reusable demo password; no demo token in frontend source.
- CORS allow-list includes `X-Demo-Token` and `X-Request-ID`.

## 7. Abuse prevention, concurrency, and cleanup

- **Rate/capacity:** per hashed IP and global window limits, active session cap, max TTL, 429 with retry metadata; DB-backed counters for multi-instance correctness.
- **Token handling:** 256-bit random token, SHA-256 hash at rest, return once, no logs, no URLs. Session expiry and revocation checked on every demo request.
- **Concurrency:** per-session workspace clones eliminate cross-visitor allocation/candidate collisions. Two sessions never share mutable financial rows.
- **Cleanup:** a scheduled worker/CLI (maintenance role) deletes sessions past expiry/revocation, then their synthetic workspaces in a controlled transaction; only `is_demo = true` rows are eligible. Opportunistic cleanup on issuance may accelerate reclamation but must not be the only mechanism.
- **Global reset:** never expose a global shared-demo reset. Reset only the current session/workspace, or expire and issue a new session.
- **Failure/rollback:** provisioning, clone, session insert, and seed rows are one transaction. Cleanup failures are logged/alerted and capacity limits prevent unbounded growth.
- **Operational:** metrics for active sessions, issuance rate, clone latency, cleanup backlog, demo API errors, and capacity. Revoke/disable demo immediately via `DEMO_ENABLED=false` and session revocation.

## 8. Failure modes and recovery

| Failure | Behavior |
|---|---|
| Demo disabled | `503 demo_unavailable`; frontend shows honest unavailable state; no fake data |
| Invalid/expired/revoked token | `401 demo_session_expired`; frontend clears sessionStorage and offers new demo session |
| Template missing/mismatched seed | 503/500 safe error; no partial workspace/session; operator reseeds template |
| Provisioning/clone failure | Transaction rollback; no session row or partial workspace |
| Rate/capacity exceeded | 429; no workspace created; retry after window |
| DB unavailable | 503 with existing error envelope; demo not served from static/fake fallback |
| Cleanup failure | Sessions remain until retry; active cap bounds growth; alert |
| Token theft/replay | Short TTL and revocation; synthetic data only; no real data; audit session |
| Cross-tenant attempt | 404/403; no workspace ID from client; RLS denies |
| Migration rollback | Reversible schema; disable demo before rollback; preserve real tenant data |
| Supabase unavailable | Demo path (no Supabase) can remain available; normal sign-in remains degraded |

## 9. Test strategy

### Unit/mocked

- Token generation, uniqueness, hash-only storage, constant-time/DB lookup behavior, no raw token in logs/audit.
- Expiry, revoked, unknown token, normal Bearer on demo route, demo token on normal route.
- Rate/capacity and clock boundaries.
- Frontend demo banner, sessionStorage (not localStorage), expiry and exit behavior; no demo path when disabled.
- No service-role or demo token in frontend bundles.

### Database/RLS (real `dueboard_app`)

- Clone function creates only `is_demo` workspace and synthetic rows; template unchanged.
- All rows are bound to the new workspace; IDs are new and references remapped.
- Demo context can read/update only its workspace; not template, other demo sessions, or real tenants.
- Normal user cannot read demo rows; demo session cannot read real rows or demo template.
- Direct app-role query without demo context sees no demo data; forged session/workspace settings fail `is_active_demo_session`.
- Audit actor is `demo`, no raw token/PII.
- Cleanup deletes only expired/revoked demo sessions/workspaces; real workspace untouched.
- Migration upgrade/downgrade; role introspection remains non-bypass.

### API

- Issuance is rate-limited and capacity-limited; concurrent issuance does not exceed caps.
- Session resolution rejects forged/expired/revoked/normal tokens.
- Demo workspace endpoints cannot accept a real workspace ID; no demo member/settings endpoints.
- Confirmation through the shared future service (Phase 5) is atomic, audited, and only changes that session's synthetic rows.
- Reset only affects the current session.
- Error envelope remains safe (no credentials/paths/SQL).

### Browser/E2E

- Public demo entry only when backend enabled; unavailable state otherwise.
- At 360/390/desktop: synthetic banner, seeded synthetic identities, no real tenant data, no horizontal overflow.
- Token in `sessionStorage`; expiry returns to honest unavailable state.
- Demo confirmation/balance/receipt flow once Phase 5/7 endpoints exist.
- Because the demo path does not use Supabase, E2E can run against a real local API + PostgreSQL with no live Supabase project. Normal authenticated tests keep their existing harness.

### Adversarial cases

- Forged/expired/replayed tokens; token from another session; client workspace ID substitution; demo token on normal `/workspaces`; normal token on `/demo`; direct SQL with app role; cross-session and real-tenant isolation; rate-limit bypass; cleanup targeting a real workspace; template modification; API response leakage.

## 10. Implementation sequence and complexity

**Prerequisite:** Phase 5 reconciliation confirmation/allocation and Phase 7 receipt state must exist for the complete demo journey. The boundary itself can be implemented before those, but public demo entry should remain disabled until the full flow is real.

1. **ADR review/security sign-off** (this document).
2. **Migration `0004_demo_boundary`:** demo tables, functions, actor type, RLS policies, grants, indexes, reversible review.
3. **Backend demo module:** opaque token issuance, session resolution, demo-only dependency/context, demo API namespace, rate limiting, cleanup command, tests.
4. **Frontend demo entry:** explicit demo-token client mode, sessionStorage lifecycle, banner, reset/exit, tests, browser evidence.
5. **Phase 5/7 integration:** reuse reconciliation confirmation, balance, and receipt services with a demo actor; no parallel fake workflow.
6. **Deployment:** enable `DEMO_ENABLED`, cleanup worker/schedule, monitoring, load/abuse tests, disable switch.

Estimated effort: **6–10 engineer-days** plus security review, depending on clone-function/RLS complexity and Phase 5/7 readiness. The highest-risk work is the security-definer clone function and the additive demo RLS matrix; both require dedicated adversarial tests.

## 11. Explicit limitations and non-goals

- This ADR is a decision, not an implementation. **No production authorization code or demo exposure is changed by this task.**
- The full demo acceptance cannot be met in Phase 3 alone: the backend has no reconciliation confirm/allocation/receipt endpoints yet. This ADR fixes the authorization design; the workflow depends on Phase 5/7.
- No live Supabase project is required for the recommended demo path, but normal authenticated sign-in and live JWKS verification remain unverified without a project.
- Opaque bearer tokens are replayable until expiry; the design limits this with short TTL, revocation, synthetic-only data, and rate limits. Do not use this token for real tenants.
- Per-session cloning consumes database rows; caps and cleanup are mandatory. A single shared demo is intentionally rejected.
- The cleanup job is a required operational component; until Phase 7/9 scheduling exists, the demo must not be enabled without a manual cleanup procedure.
- The template remains a synthetic hidden workspace; if its seed version changes, provisioning must be versioned and old sessions invalidated.
- No AI write authority, no service-role browser access, no BYPASSRLS, no shared privileged credentials, and no ordinary tenant exposure.
- A formal penetration test and live abuse testing are still required before a public launch.

## 12. Recommendation summary

**Adopt B + C:** opaque server-issued demo credential, per-session synthetic workspace clone, explicit demo-only API/auth context, additive demo-only RLS policies, revoked/expired session checks, rate limits, audit actor `demo`, and scheduled cleanup.

This is safer than Supabase anonymous auth (no unavailable provider dependency, fewer anonymous-account controls), safer than a single server token over a shared demo (no cross-visitor financial collisions), and the only option that supports the required confirmation journey without weakening ordinary tenant isolation. It does not require a live Supabase project, but the complete demo workflow remains blocked until Phase 5/7 APIs exist.
