# ADR 0016 — Composite workspace-aware foreign keys

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0014

## Context

A single-column foreign key such as `fee_obligations.student_id → students.id` would allow an obligation in workspace A to reference a student in workspace B if the application made a mistake. RLS protects row visibility but does not, by itself, guarantee that parent/child rows belong to the same tenant. Cross-tenant links would corrupt reporting and could create confusing authorization paths.

## Decision

Every workspace-scoped table carries a non-null `workspace_id`. Parent tables expose a composite unique key `(workspace_id, id)`. Child relationships use composite foreign keys:

- `(workspace_id, student_id) → students(workspace_id, id)`
- `(workspace_id, fee_structure_id) → fee_structures(workspace_id, id)`
- `(workspace_id, import_id) → statement_imports(workspace_id, id)`
- `(workspace_id, transaction_id) → imported_transactions(workspace_id, id)`
- `(workspace_id, obligation_id) → fee_obligations(workspace_id, id)`
- `(workspace_id, allocation_id) → payment_allocations(workspace_id, id)`
- `(workspace_id, reminder_id) → reminders(workspace_id, id)`

`reminder_obligations` is modeled as a workspace-scoped entity with its own UUID, composite foreign keys to both parents, and a unique `(workspace_id, reminder_id, obligation_id)` constraint.

A direct `workspace_id → workspaces.id` foreign key is also retained for workspace-rooted tables. Workspace ID triggers reject updates that attempt to change tenant ownership.

## Consequences

### Positive

- The database rejects cross-workspace parent links regardless of application correctness.
- RLS and relational integrity reinforce each other.
- Association tables cannot bridge two tenants.

### Negative

- More composite unique constraints and indexes.
- ORM relationships require explicit composite `foreign_keys` and occasional overlap declarations.
- Some SQLAlchemy updates must supply both workspace and parent IDs.

### Mitigations

- Integration tests attempt cross-workspace parent links for every affected relationship and expect database errors.
- Models declare relationships explicitly and are mapper-configured in tests.
- `alembic check` keeps models and migrations aligned.

## Alternatives considered

- **Single-column FKs plus application checks:** rejected; insufficient for tenant integrity.
- **Global parent IDs only:** rejected; IDs are unique but do not prove workspace ownership.
- **RLS alone:** rejected; RLS controls visibility, not relational consistency.

## Follow-ups

- Phase 4/5 services must use the same workspace ID for parent and child writes.
- Any new workspace-scoped entity must include composite FKs and RLS policies in the same migration.
