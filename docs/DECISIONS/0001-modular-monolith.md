# ADR 0001 — Modular monolith and repository layout

- **Status:** Accepted
- **Date:** 2026-12-23
- **Deciders:** Engineering
- **Related:** ADR 0005, ADR 0008

## Context

DueBoard must ship a correct, demonstrable reconciliation product quickly. The domain has clear boundaries (identity, students, fees, imports, reconciliation, payments, notifications, reporting, audit, AI), but traffic and team size do not justify distributed systems. Financial correctness depends on transactional consistency across allocation, obligation state, audit, and outbox writes. Splitting those writes across services would introduce distributed transactions and failure modes with no product benefit.

## Decision

Build a **modular monolith** with two deployables:

1. **API** — FastAPI application exposing `/api/v1`.
2. **Worker** — a separate process consuming the PostgreSQL outbox.

The repository contains `frontend/`, `backend/`, `docs/`, `infra/`, and `.github/`. Backend modules live under `app/domain/<module>` with explicit service interfaces; routers contain no business logic. Cross-module dependencies go through services, not direct repository access. The worker shares domain code but uses a narrow database role.

## Consequences

### Positive

- Financial mutations are single-database transactions, satisfying atomicity and audit invariants.
- One codebase, one migration history, simpler CI and local development.
- Module boundaries can be enforced with imports and review, and extracted later only if justified.
- The worker is the only split, and only because asynchronous retry is operationally useful.

### Negative

- A single API deployment is a coarse scaling unit; acceptable for the target user base.
- Boundary discipline must be maintained by review and tests; nothing physically prevents cross-module SQL shortcuts.
- Worker and API share a release cadence.

### Mitigations

- Code review checklist and module import rules (lint/architecture tests where practical).
- Repositories are module-private by convention; services are the public surface.
- No separate service is introduced without a superseding ADR and a concrete need.

## Alternatives considered

- **Microservices per domain:** rejected; distributed financial transactions and operational overhead.
- **Single process including the worker:** rejected; background retries would compete with request latency and complicate deployment.
- **Serverless functions per endpoint:** rejected; weaker control over connection pooling, transactions, and worker lifecycle.

## Follow-ups

- Document module dependency rules in `ARCHITECTURE.md` (done) and enforce where tooling allows.
- Revisit only if a measured scaling or isolation need emerges.
