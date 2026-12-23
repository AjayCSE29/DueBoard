# ADR 0013 — Separate obligation lifecycle from derived settlement

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0003, ADR 0007, ADR 0016

## Context

The Phase 0 data model stored an obligation `status` with both lifecycle values (`waived`, `cancelled`) and settlement values (`pending`, `partially_paid`, `paid`). Settlement is derived from confirmed allocations, while lifecycle is an explicit human decision. Storing both in one mutable column creates two sources of truth and invites drift: a confirmed allocation could update one field while another code path leaves the status stale.

## Decision

- Persist only **lifecycle state** on `fee_obligations`: `active`, `waived`, or `cancelled`, with waiver reason rules enforced by database checks.
- Never store `pending`, `partially_paid`, or `paid` on the table.
- Derive settlement in the `fee_obligation_balances` view:
  - `paid_paise` = sum of posted allocations;
  - `outstanding_paise` = obligation amount minus posted allocations;
  - `settlement_status` = `pending`, `partially_paid`, `paid`, `waived`, or `cancelled`.
- Create the view with `security_invoker = true` so base-table RLS still applies for the runtime role.
- Reconciliation candidates and AI suggestions cannot write lifecycle or settlement state. Only confirmed allocations affect settled amounts; only explicit human lifecycle actions change lifecycle state.

## Consequences

### Positive

- One authoritative lifecycle field and one derived settlement computation.
- Impossible for stored settlement status to drift from allocations.
- Reporting reads a consistent derived view under the same RLS context.
- Waiver/cancel remains an auditable lifecycle decision.

### Negative

- Settlement queries must join or read the view rather than a table column.
- The view must be recreated if its columns change in a future migration.
- Over-allocation has no database aggregate constraint; later service transactions must lock and validate it (documented for Phase 4/5).

### Mitigations

- Integration tests assert partial and paid settlement values from posted allocations.
- The view is explicitly granted to the app role and RLS-scoped.
- `alembic check` prevents model/migration drift.

## Alternatives considered

- **Store settlement status and update it transactionally:** rejected; duplicate state and drift risk.
- **Store only status with triggers:** rejected; more complexity and still duplicates derivation.
- **Compute in application code only:** rejected; reporting and future SQL would diverge.

## Follow-ups

- Phase 4/5 add allocation workflows with row-locked over-allocation checks.
- Any change to settlement semantics requires a new view version and ADR.
