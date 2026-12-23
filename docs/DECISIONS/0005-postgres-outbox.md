# ADR 0005 — PostgreSQL transactional outbox; no Kafka or Valkey in the MVP

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0001, ADR 0008

## Context

DueBoard needs reliable asynchronous work: receipts, reminder-related processing, exports, and later notification attempts. The critical requirement is that a committed financial mutation must not be lost if a background step fails, and a retried background step must not duplicate money records. The MVP has a small user base and must stay portable. Kafka, Valkey/Redis, and K3s are explicitly out of scope for the initial product.

## Decision

Use a **PostgreSQL transactional outbox**:

1. A business transaction writes its domain change and an `outbox_events` row in the same database transaction.
2. A separate worker process claims unpublished rows with `FOR UPDATE SKIP LOCKED`.
3. Consumers are idempotent by event ID and by domain uniqueness constraints.
4. Failures increment attempts and record a sanitized error; retries are bounded and observable.
5. No Kafka, Redis/Valkey, vector database, or separate message broker in the MVP.

## Consequences

### Positive

- Atomicity between financial state and the event that describes it.
- One datastore to operate, back up, and reason about.
- No new infrastructure required for the public demo.
- Idempotency is enforced by the same database that stores the financial truth.

### Negative

- Polling adds small latency and database load compared with a dedicated broker.
- Outbox cleanup and retention require operational care.
- Throughput is bounded by PostgreSQL for this path; acceptable for target scale.

### Mitigations

- Indexed partial index on unpublished rows; bounded batch size.
- Idempotent consumers and unique financial constraints.
- Documented backlog and retry metrics; worker can be restarted safely.
- A later Kafka bridge can read the same outbox without changing domain code (Phase 10).

## Alternatives considered

- **Kafka:** operationally heavy and unnecessary for MVP volume; deferred.
- **Valkey/Redis queue:** adds a second stateful dependency and risks treating a cache as truth.
- **In-process background tasks:** lose work on restart and blur request/background failure boundaries.
- **Direct synchronous side effects:** violate atomicity and retry safety.

## Follow-ups

- Phase 1 establishes the migration and worker skeleton; Phase 7 exercises real consumers.
- Phase 10 may add an adapter to publish outbox rows to Kafka, preserving PostgreSQL as source of truth.
