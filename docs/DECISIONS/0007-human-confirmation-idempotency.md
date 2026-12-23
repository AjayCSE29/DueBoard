# ADR 0007 — Human confirmation with atomic, idempotent mutation

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0003, ADR 0006

## Context

Statement rows are evidence, not payments. A deterministic score or AI explanation can be wrong. Financial mutations must be authorized, auditable, and safe under retries and concurrent requests. Network retries, double-clicks, and worker replays must not create duplicate allocations or receipts.

## Decision

- A reconciliation suggestion is advisory and never changes payment or obligation status.
- Only an authorized workspace member with the right capability can confirm or reject.
- Confirmation executes in **one database transaction**:
  1. lock the transaction and affected obligation rows;
  2. validate membership, capability, amount, and remaining balance;
  3. insert exactly one allocation;
  4. update the obligation status from derived totals;
  5. append exactly one audit event;
  6. append the outbox event.
- A transaction is allocated at most once via a unique constraint on `transaction_id`.
- Confirmations require an **idempotency key** scoped to the workspace; repeats return the stored outcome, and a different key for the same transaction conflicts.
- Rejection records actor, time, and optional note, and appends an audit event.
- Reversals and corrections append new records; nothing is deleted or silently rewritten.
- Receipts are derived from confirmed allocations and are idempotent per allocation.

## Consequences

### Positive

- Financial truth changes only through explicit human action.
- Retries and double submissions are safe.
- Audit history explains who changed what and when.
- Concurrent confirmation cannot create duplicate money records.

### Negative

- More endpoints and UI steps than an auto-match flow.
- Idempotency records require expiry and cleanup.
- Row locking can serialize confirmations on the same obligation; acceptable at target scale.

### Mitigations

- Clear UI showing evidence, uncertainty, and the exact effect of confirmation.
- Idempotency cleanup in the worker.
- Concurrency tests for two confirmations and over-allocation.
- Rollback-injection tests to prove atomicity.

## Alternatives considered

- **Automatic confirmation above a score threshold:** rejected; violates the product rule and human authority.
- **Client-side confirmation state:** rejected; untrusted.
- **Last-write-wins updates without idempotency:** rejected; duplicate payments are unacceptable.
- **Delete-on-reversal:** rejected; destroys audit history.

## Follow-ups

- Phase 5 implements confirm/reject and tests concurrency/idempotency.
- Phase 8 completes failure-injection and isolation evidence.
