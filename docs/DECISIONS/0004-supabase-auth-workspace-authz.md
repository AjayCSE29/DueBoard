# ADR 0004 — Supabase Auth with server-authoritative workspace authorization

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0001, ADR 0008

## Context

DueBoard needs authentication, a managed PostgreSQL database, and private file storage without building identity infrastructure. It also must guarantee strict tenant isolation for financial data. Supabase provides Auth, PostgreSQL, and Storage, but frontend possession of an anon key and a client-supplied workspace ID must never be sufficient authorization. The backend must remain authoritative even if RLS is misconfigured.

## Decision

- Use **Supabase Auth** for sign-in and access tokens.
- The frontend sends the access token as a Bearer token to the FastAPI API.
- The API **verifies the token server-side** against Supabase JWKS, including signature, issuer, audience, expiry, and an asymmetric algorithm allow-list.
- The API resolves **workspace membership from PostgreSQL on every request** and applies explicit role capability checks.
- Workspace-scoped routes carry a workspace ID as a request value; it is validated against membership, never trusted.
- The API connects as a **non-bypass role** (`dueboard_app`) and sets `app.current_user_id` and `app.current_workspace_id` per transaction for **RLS defense in depth**.
- Migrations/seeding use a separate role; the Supabase service-role key is server-only and never used for ordinary tenant-scoped request handling.

## Consequences

### Positive

- Managed identity and password/session handling without storing credentials.
- Two independent isolation layers: API authorization and RLS.
- Auditable membership and roles in our own database.
- Demo and real workspaces use the same model with an `is_demo` flag.

### Negative

- More moving parts than a single in-app auth system; Supabase outage affects sign-in.
- Token verification and JWKS caching must be implemented and tested carefully.
- RLS context must be set correctly on every transaction; a missed `SET LOCAL` fails closed but returns no rows.

### Mitigations

- Central database session helper sets context before any query in request scope.
- Tests connect as the non-bypass role and prove foreign rows are invisible.
- Startup configuration validation for issuer/audience/JWKS.
- No production code path decodes and trusts a token without verification.

## Alternatives considered

- **Supabase client-only authorization via RLS:** rejected; the API must be authoritative and testable, and RLS alone is insufficient defense in depth.
- **Custom auth:** unnecessary risk and scope for the MVP.
- **Clerk/Auth0:** viable, but Supabase is already selected for database/storage and reduces vendor sprawl.

## Follow-ups

- Phase 2 implements and tests verification and RLS.
- Phase 8 completes the authorization matrix and isolation evidence.
