# ADR 0014 — Row Level Security with transaction-local workspace context

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0004, ADR 0016
- **Superseded in part:** Membership write policies by ADR 0017

## Context

Workspace isolation must hold even if an API query forgets a `WHERE workspace_id` clause. The runtime role must not own tables, bypass RLS, or retain context across pooled requests. Membership policies can recurse if they query the same table they protect, and demo data must not become reachable through an ordinary membership or a client-supplied workspace ID.

## Decision

- The API connects as **`dueboard_app`**: non-owner, `NOBYPASSRLS`, no schema creation, no delete privileges.
- Every request transaction sets **transaction-local** `app.current_user_id` and, after membership resolution, `app.current_workspace_id` using `set_config(..., true)`.
- RLS is enabled on all 16 business tables. Missing or invalid context yields no rows or a policy violation, never access.
- Workspace data policies require:
  - `workspace_id = app.current_workspace_id()`, and
  - `app.is_workspace_member(workspace_id, app.current_user_id())`.
- Business write policies require `owner`, `admin`, or `tutor`; viewer access is read-only. Membership writes are owner-only per ADR 0017.
- Membership recursion is avoided with:
  - a self-membership SELECT policy for `GET /me/workspaces` and membership resolution;
  - a bounded owner/admin membership policy for workspace context;
  - `SECURITY DEFINER` helper functions that read membership/workspace tables directly, with fixed `search_path = pg_catalog`, fully qualified table names, typed arguments, no dynamic SQL, and minimal privileges.
- Helper functions are owned by the migration role and executable only by the app role.
- Demo workspaces are excluded from every membership/role helper and from the self-membership policy. Ordinary tenant membership cannot read demo rows; a future demo boundary must be explicit.
- Workspace creation uses RLS rather than the migration role:
  - insert a non-demo workspace with `created_by = current_user`;
  - set workspace context;
  - insert the creator's owner membership, allowed only when the workspace creator matches.
- A trigger rejects changes to `workspace_id` and to workspace identity fields (`created_by`, `is_demo`).
- `audit_events` is append-only for the app role: SELECT/INSERT only, no UPDATE/DELETE/TRUNCATE, and no update/delete policies.
- The migration revokes access from Supabase `anon`/`authenticated` roles if they exist, because the intended access path is the FastAPI backend.

## Consequences

### Positive

- Defense in depth: API authorization plus database isolation.
- Pooled connections cannot carry context after commit because settings are transaction-local.
- Cross-tenant inserts and updates are blocked by policies, independent of service code.
- Demo data is unreachable through ordinary tenant access.
- Audit history cannot be tampered with by the runtime role.

### Negative

- Every request must set context inside a transaction; a missed context fails closed but also breaks the request.
- `SECURITY DEFINER` helpers are a small, security-sensitive surface that must stay minimal and tested.
- App-role privileges are narrower than a typical ORM role; future features need explicit grants.

### Mitigations

- Central `user_transaction`/`workspace_transaction` helpers set context.
- Integration tests use the real `dueboard_app` role, never the migrator or superuser, to claim isolation.
- Introspection tests require RLS and policies on every table.
- Helper functions have fixed search paths and no dynamic SQL.

## Alternatives considered

- **Application-only scoping:** rejected; one missed predicate leaks data.
- **Recursive membership policies:** rejected; PostgreSQL rejects or becomes fragile.
- **Service-role requests:** rejected; bypasses tenant isolation and violates the security model.
- **Persistent session settings:** rejected; pooled connections would leak context.

## Follow-ups

- Phase 4/5 add member-management endpoints and policies for removing/adding members, still without granting delete on financial history.
- Phase 8 expands the authorization/isolation matrix and adds live Supabase RLS verification.
