# Architecture Decision Records

ADRs capture choices that are costly to reverse. Each record states context, decision, consequences, and alternatives. Superseding a decision requires a new ADR, not an edit that hides history.

| ADR | Title | Status | Date |
|---|---|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith and repository layout | Accepted | 2026-12-23 |
| [0002](0002-react-vite-spa.md) | React 19 + Vite SPA instead of Next.js | Accepted | 2026-12-23 |
| [0003](0003-integer-paise-money.md) | Money as integer paise | Accepted | 2026-12-23 |
| [0004](0004-supabase-auth-workspace-authz.md) | Supabase Auth with server-authoritative workspace authorization | Accepted | 2026-12-23 |
| [0005](0005-postgres-outbox.md) | PostgreSQL transactional outbox; no Kafka or Valkey in MVP | Accepted | 2026-12-23 |
| [0006](0006-ai-bounded-assistant.md) | AI as a bounded, server-only assistant | Accepted | 2026-12-23 |
| [0007](0007-human-confirmation-idempotency.md) | Human confirmation with atomic idempotent mutation | Accepted | 2026-12-23 |
| [0008](0008-deployment-topology.md) | Vercel + Railway + Supabase deployment topology | Accepted | 2026-12-23 |
| [0009](0009-statement-dedup.md) | Statement dedupe by file checksum and row fingerprints | Accepted | 2026-12-23 |
| [0010](0010-python-tooling-strictness.md) | Python 3.13, uv, Ruff, and strict mypy | Accepted | 2026-12-23 |
| [0011](0011-frontend-foundation.md) | React 19 + Vite foundation with deferred routing and tested money formatting | Accepted | 2026-12-23 |
| [0012](0012-health-errors-request-id.md) | Health, error envelope, request ID, and CORS contract | Accepted | 2026-12-23 |
| [0013](0013-obligation-lifecycle-vs-settlement.md) | Separate obligation lifecycle from derived settlement | Accepted | 2026-12-23 |
| [0014](0014-rls-tenant-isolation.md) | RLS with transaction-local workspace context | Accepted | 2026-12-23 |
| [0015](0015-jwt-verification.md) | JWT verification through Supabase JWKS with PyJWT | Accepted | 2026-12-23 |
| [0016](0016-composite-workspace-foreign-keys.md) | Composite workspace-aware foreign keys | Accepted | 2026-12-23 |
| [0017](0017-owner-only-membership-mutations.md) | Owner-only workspace membership mutations | Accepted | 2026-12-23 |
| [0018](0018-frontend-shell-and-data-stack.md) | Frontend shell, authentication, typed data stack, and demo boundary | Accepted | 2026-12-23 |
| [0019](0019-demo-authorization-boundary.md) | Secure public-demo authorization boundary (privilege-graph review) | **Proposed** | 2026-12-23 |
| [0020](0020-fee-obligation-period-semantics.md) | Fee obligation period semantics and materialization contract | **Proposed** | 2026-12-23 |

## When to add an ADR

Add one when a decision:

- changes a financial invariant or transaction boundary;
- changes authentication, authorization, or encryption;
- adds infrastructure or a stateful dependency;
- changes the deployment topology or data retention;
- constrains future module design.

Do not use ADRs for routine implementation details.
