# ADR 0012 — Health, error envelope, request IDs, and CORS contract

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0004, ADR 0008

## Context

Operational readiness must be distinguishable from process liveness, and failures must be observable without exposing credentials, SQL, or internal paths. The frontend needs a stable error shape and a correlation identifier. Readiness must be testable without making every test depend on a live database.

## Decision

- `GET /health/live` returns `200 {"status":"ok"}` without touching the database.
- `GET /health/ready` calls an injectable database checker. Success returns `200 {"status":"ready"}`. Missing or unreachable configuration returns `503` with the standard error envelope. Bodies never include connection strings, credentials, driver errors, or stack traces.
- The database checker lazily creates a SQLAlchemy engine, uses a bounded connect timeout, runs `SELECT 1`, and wraps failures in a typed `DatabaseUnavailableError`.
- Errors use `{"error": {"code", "message", "request_id", "details"?}}`. Validation details include location, message, and type but not input values.
- Request IDs are accepted from the configured header only if they match `[A-Za-z0-9._-]{8,64}`; otherwise a UUID4 hex ID is generated. The ID is stored in request state and a context variable, returned in the response header, and included in errors.
- CORS allows only explicit configured origins, no credentials, and a limited method/header set.
- Startup validation rejects production without `DATABASE_URL` and rejects non-PostgreSQL URLs or wildcard CORS origins.

## Consequences

### Positive

- Load balancers can restart based on liveness and remove instances based on readiness.
- Tests can override the readiness checker deterministically while retaining one real unreachable-database test.
- Clients can correlate errors without learning internals.
- CORS cannot accidentally become a wildcard.

### Negative

- Readiness is only as strong as `SELECT 1`; it does not prove migrations or schema correctness.
- The catch-all exception handler runs outside request middleware, so it must set the request ID header itself.
- Custom headers on CORS require explicit configuration.

### Mitigations

- Phase 2 adds migration/schema checks and authentication readiness where useful.
- Tests assert redaction for both handled and unhandled errors.
- Health endpoints are excluded from business-error handling; they return safe shapes directly.

## Alternatives considered

- **Live and ready as one endpoint:** rejected; a database outage should not restart the process.
- **Return driver exception text:** rejected; risks leaking credentials and internal details.
- **Trust any incoming request ID:** rejected; log injection and unbounded values.
- **Wildcard CORS:** rejected; unsafe and unnecessary for an authenticated API.

## Follow-ups

- Phase 2 verifies database role/RLS readiness after migrations.
- Phase 8 adds structured request logs and alerting without logging payloads.
