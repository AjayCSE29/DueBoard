# ADR 0015 — JWT verification through Supabase JWKS with PyJWT

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0004, ADR 0014

## Context

Supabase Auth issues user access tokens, but the API must verify them itself. Decoding claims without signature verification would let any caller forge identity. Supabase supports asymmetric signing keys published through JWKS; legacy HS256 shared-secret verification is unsuitable for a JWKS-only backend because it would require the project's shared secret and weakens the trust model. The API needs bounded outbound behavior and must never use the service-role key for user authentication.

## Decision

- Use **PyJWT with `cryptography`** for mature asymmetric verification.
- Verify tokens against the project JWKS at:
  `https://<project>.supabase.co/auth/v1/.well-known/jwks.json`.
- Derive issuer (`/auth/v1`) and JWKS URL from `SUPABASE_URL`; if explicitly configured, validate that both stay on the project origin and expected paths. Arbitrary JWKS hosts are rejected.
- Support **ES256 and RS256** only. Reject `alg: none`, HS256, and all other algorithms before key lookup.
- Require and verify `exp`, `iat`, `sub`, `iss`, and `aud`; verify `nbf` when present. Validate `sub` as a UUID.
- Verify the token `kid` against cached JWKS keys. Unknown keys trigger at most one bounded refresh, subject to a minimum refresh interval.
- Cache JWKS with a bounded TTL (default 300s) and refresh lock. Configured HTTP timeout (default 5s), no redirect following, and local-key tests keep CI offline.
- Map token failures to `401 unauthorized`. Map JWKS/provider outage to `503 auth_unavailable` with no details.
- Expose only a typed `AuthenticatedUser(user_id)` to endpoints. No unverified claims are passed through.
- Never use the Supabase service-role key to validate a user or authorize a workspace.
- Workspace authorization always resolves membership from PostgreSQL after token verification.

## Consequences

### Positive

- Forged or tampered tokens cannot authenticate.
- Key rotation is supported without per-request network calls.
- Offline unit tests can exercise the full verifier with generated keys and mocked JWKS.
- Provider outages are distinguishable from bad credentials without leaking internals.

### Negative

- Supabase projects using only a legacy HS256 signing key cannot use this JWKS-only path; they must enable an asymmetric signing key.
- JWKS verification requires a network path to Supabase on cold cache/rotation.
- Two failure modes (401 and 503) must be documented for clients.

### Mitigations

- Tests cover ES256/RS256, expiry, `nbf`, signature, issuer, audience, subject, unknown kid, rotation, unsupported algorithms, `alg:none`, HS256, timeouts, malformed JWKS, and cache behavior.
- No test uses real signing material or live Supabase.
- `SUPABASE_URL`, issuer, JWKS URL, and audience are server-side settings validated at startup.

## Live verification status

No live Supabase project credentials or JWKS configuration existed in the Phase 2 environment. Verification is implemented and tested with generated keys and a mocked JWKS; **live Supabase JWKS verification has not been performed**. Do not claim it has.

## Alternatives considered

- **Supabase JS/client-only trust:** rejected; the backend must verify identity.
- **HS256 shared-secret verification:** rejected for the JWKS path; do not weaken production.
- **Decode without verification:** prohibited.
- **Auth0/Clerk:** unnecessary vendor change; Supabase remains the identity provider.

## Follow-ups

- Before production, enable asymmetric Supabase signing and record an observed live JWKS verification.
- Phase 8 tests authentication under rotation and provider failure against the deployed environment.
