# ADR 0017 — Owner-only workspace membership mutations

- **Status:** Accepted
- **Date:** 2026-12-23
- **Supersedes:** The membership write-policy portion of ADR 0014
- **Related:** ADR 0014, ADR 0015

## Context

Phase 2 originally gave `admin` the same capability set as `owner` for workspace settings and membership writes. That contradicted `docs/PRODUCT_SPEC.md`, which reserves workspace settings and member management for owners while allowing admins to run day-to-day fee operations. Database policies also allowed admins to insert non-owner memberships and update non-owner memberships. Both layers needed correction without rewriting the applied `0002` migration.

## Decision

- Owner is the **only** role with `MANAGE_WORKSPACE` and `MANAGE_MEMBERS`.
- Owner is the only role with `MANAGE_AI` until Phase 6 defines narrower agent-specific access.
- Admin retains business capabilities (students, fees, imports, reconciliation, reminders), audit visibility, and a new read-only `VIEW_MEMBERS` capability.
- Tutor retains business capabilities but no audit, member, settings, or AI management.
- Viewer retains read-only workspace and audit visibility. Tutor no longer inherits audit visibility by accident.
- Admin may read the full member list (`VIEW_MEMBERS`), but cannot add, remove, promote, demote, or change owner privileges.
- API:
  - `GET /workspaces/{id}/members` requires `VIEW_MEMBERS` (owner/admin).
  - `POST`, `PATCH`, `DELETE` membership routes require `MANAGE_MEMBERS` (owner).
  - Services repeat the capability check so a future caller cannot bypass the route dependency.
  - Last-owner removal/demotion is rejected by the service.
  - Membership mutations write audit events in the same transaction.
- Database migration `0003_owner_membership`:
  - drops the Phase 2 admin insert/update policies;
  - creates owner-only insert/update/delete policies;
  - grants DELETE on `workspace_members` to the app role solely so owners can remove members;
  - keeps the creator's initial owner-membership path;
  - keeps the owner/admin SELECT policy for member-list visibility;
  - downgrade restores the exact Phase 2 policies and revokes the DELETE grant.

## Consequences

### Positive

- API capability checks and RLS agree: admins cannot mutate memberships even if endpoint code is wrong.
- Members can be removed by owners, closing the previous Phase 2 gap.
- Admin read visibility is explicit and separate from mutation authority.
- No applied migration was rewritten; rollback is possible.

### Negative

- The app role now has DELETE privilege on `workspace_members`; this is constrained by owner-only RLS.
- The database itself does not prevent deleting the final owner; the service does. A direct owner-role SQL client could still orphan a workspace, and this is documented as a follow-up.
- Membership changes generate audit rows in the same transaction; an audit failure rolls the membership change back.

### Mitigations

- Regression tests cover admin/tutor/viewer denial at API and RLS layers, owner operations, forged roles/workspace IDs, and member-list visibility.
- RLS tests always use `dueboard_app`.
- Migration downgrade is tested.

## Alternatives considered

- **Keep admin writes and only change API capabilities:** rejected; a missing service check would still permit DB writes.
- **Edit migration 0002:** rejected; it has been applied and merged.
- **Grant DELETE on all tables:** rejected; delete remains limited to `workspace_members` and owner policy.
- **Allow admins to manage non-owner members:** rejected; contradicts the product role model.

## Follow-ups

- Phase 4/5 should add a database-level last-owner guard if direct SQL administration becomes a supported path.
- Phase 6 must define whether AI usage is a separate capability and, if so, grant it by role explicitly.
