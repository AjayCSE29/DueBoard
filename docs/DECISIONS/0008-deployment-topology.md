# ADR 0008 — Vercel + Railway + Supabase deployment topology

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0001, ADR 0004, ADR 0005

## Context

DueBoard needs a public, reliable demo and a credible production path without operating a cluster. The frontend is a static SPA; the backend is a long-running FastAPI process plus a worker; PostgreSQL, Auth, and Storage are managed. Portability and honest operational documentation matter more than infrastructure novelty.

## Decision

- **Frontend:** Vercel static build of the Vite SPA, SPA rewrite, public `VITE_*` configuration only.
- **API and worker:** Railway running immutable Docker images from the same backend build, with separate start commands, health checks, and server-only secrets.
- **Database, auth, storage:** Supabase PostgreSQL, Auth, and a private storage bucket. Migrations via Alembic as a dedicated role.
- **CI/CD:** GitHub Actions for checks; deployment triggered from `main` after green checks.
- **Homelab/K3s:** Phase 10 only, behind adapters, never required by the public demo.

The domain code must not import host-specific SDKs outside integration adapters, so the same images can run elsewhere.

## Consequences

### Positive

- Minimal operational burden for the MVP.
- Clear separation: static frontend, API/worker runtime, managed data plane.
- The public demo has no homelab dependency.
- Images remain portable to another container host later.

### Negative

- Three vendors with separate secret stores and billing.
- Railway cold starts/limits and Vercel plan constraints must be validated.
- Supabase connection pooling and role configuration require care for migrations versus runtime.

### Mitigations

- Explicit environment validation and health checks.
- Documentation of secrets and deployment steps in Phase 9.
- Migration connections separated from request connections.
- Smoke tests after deploy; rollback procedure documented.

## Alternatives considered

- **Single VPS with Docker Compose:** viable for portfolio but weaker managed reliability and more operational work.
- **Kubernetes/K3s now:** rejected as premature and explicitly out of MVP scope.
- **Serverless API:** rejected due to connection pooling, worker lifecycle, and transaction control concerns.
- **Vercel-only full stack:** rejected because the backend is FastAPI and the worker needs a long-running process.

## Follow-ups

- Phase 9 validates plan limits, cold start, and connection pooling.
- Record any deviation (for example, worker host changes) in a new ADR.
