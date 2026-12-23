# ADR 0020 — Fee Obligation Period Semantics and Materialization Contract

- **Status:** Accepted
- **Date:** 2026-12-23
- **Approved:** 2026-12-23
- **Implemented by:** Phase 4E (fee-obligation materialization)
- **Hardened by:** Phase 4F (audit-sequence activation ordering, `clock_timestamp()` capture, partial-period explanations)
- **Related:** ADR 0003 (integer paise), ADR 0007 (idempotent financial mutation), ADR 0013 (lifecycle vs derived settlement), ADR 0014 (RLS), ADR 0016 (composite workspace foreign keys), Phase 4C (fee-structure management API)
- **Decision owners:** Product owner + engineering
- **Scope:** Approved billing policy and materialization contract. Phase 4E implements automatic current-plus-next materialization, the overlap safeguard, and the reactivation boundary. Phase 4F hardens activation timestamp ordering and adds partial-period explanations plus read-only ledger queries governed by the same settlement contract. Historical backfill, obligation lifecycle mutations, payments, and frontend work remain out of scope.

## 1. Summary

DueBoard has a recurring fee-structure template (`fee_structures`) and an individual obligation table (`fee_obligations`), but the product specifications do not yet define how calendar periods are derived from a structure's cadence, `start_date`, `end_date`, `due_day`, and active state.

This ADR records the approved deterministic, calendar-aligned billing policy and idempotent materialization contract. The product owner approved the recommended defaults in section 5. Phase 4E implements this contract without adding a schema migration.

## 2. Context and problem statement

The current product requirement is directional:

> DueBoard materializes fee obligations for the current and upcoming periods. (`PRODUCT_SPEC.md`, Journey B; FR-FEE-02)

The schema provides only these recurrence inputs:

| Fee-structure field | Current constraint |
|---|---|
| `amount_paise` | `BIGINT`, `CHECK (amount_paise > 0)` |
| `cadence` | `monthly`, `quarterly`, `custom` |
| `due_day` | Integer 1–28 |
| `start_date` | `DATE`, not null |
| `end_date` | `DATE`, null allowed, must be `>= start_date` |
| `is_active` | Boolean, default true |

The obligation table also requires a concrete `period_start`, `period_end`, and `due_date`. Nothing in the current schema chooses those dates.

Without an explicit contract, implementers could reasonably disagree on:

- calendar months versus rolling periods anchored to `start_date`;
- calendar quarters versus rolling three-month periods;
- which month in a quarter receives the due date;
- how to treat a structure that starts or ends mid-period;
- whether partial periods are skipped, charged in full, or prorated;
- whether a rerun, concurrent worker, or reactivation creates duplicates;
- what happens to already-generated obligations when a structure changes.

Those disagreements would produce different financial histories from the same inputs. This ADR resolves them as an approved contract.

## 3. Existing schema and constraints

### 3.1 Fee structure

`fee_structures` is workspace-scoped and references a student through a composite foreign key:

- `(workspace_id, student_id) → students(workspace_id, id)` with `ON DELETE CASCADE`.
- Unique `(workspace_id, id)`.
- `CHECK (amount_paise > 0)`.
- `CHECK (cadence IN ('monthly', 'quarterly', 'custom'))`.
- `CHECK (due_day BETWEEN 1 AND 28)`.
- `CHECK (end_date IS NULL OR end_date >= start_date)`.
- Index `(workspace_id, student_id, is_active)`.

Phase 4C implements template management only. It does not generate obligations, and its update path deliberately never rewrites obligations. Phase 4E uses the same schema unchanged to materialize eligible obligations.

### 3.2 Fee obligation

`fee_obligations` stores:

- `workspace_id`, `student_id`, optional `fee_structure_id`;
- `period_start`, `period_end` with `CHECK (period_end >= period_start)`;
- `due_date`;
- `amount_paise` with `CHECK (amount_paise > 0)`;
- `lifecycle_status` (`active`, `waived`, `cancelled`) with waiver-reason checks;
- `created_at`, `updated_at`.

It has composite workspace foreign keys to `students` and `fee_structures`, a unique `(workspace_id, id)`, and two partial unique indexes:

```text
Ad-hoc:     (workspace_id, student_id, period_start, period_end)
            WHERE fee_structure_id IS NULL

Structured: (workspace_id, student_id, fee_structure_id, period_start, period_end)
            WHERE fee_structure_id IS NOT NULL
```

The structured partial unique index is the database's final duplicate guarantee for materialized periods. Application-only duplicate checks are not sufficient.

### 3.3 Settlement is derived, never stored

`fee_obligation_balances` (created with `security_invoker = true`) derives:

- `paid_paise` from posted allocations;
- `outstanding_paise = obligation.amount_paise - paid_paise`;
- `settlement_status` as `pending`, `partially_paid`, `paid`, or the overriding lifecycle value `waived`/`cancelled`.

No materialization step may write settlement state. See ADR 0013.

### 3.4 Audit, RLS, and tenant isolation

- Business tables use RLS with transaction-local `app.current_user_id` and `app.current_workspace_id`.
- Workspace writes require owner/admin/tutor roles under the current policies.
- Composite workspace foreign keys reject cross-workspace parent links even if application code is wrong.
- Audit events are append-only and must be written in the same transaction as the financial mutation.
- `record_audit_event()` accepts `USER`, `SYSTEM`, and `WORKER` actors; a system/worker actor carries no user ID but still requires transaction-local workspace context.
- The service-role key is not an authorization shortcut for request handling.

## 4. Decisions already established by the current documentation

These are not open for reinterpretation in this ADR:

1. **Money is integer paise.** No floats, decimal rupee arithmetic, or JSON decimal amounts. See ADR 0003.
2. **Lifecycle and settlement are separate.** Only `active`, `waived`, `cancelled` are stored. Settlement is derived. See ADR 0013.
3. **Custom cadence is not an automatic calendar schedule.** `DATA_MODEL.md` states that `custom` requires an explicit obligations workflow and is not auto-generated unless implemented and tested.
4. **Database uniqueness is authoritative for structured periods.** The structured partial unique index must prevent duplicate `(workspace_id, student_id, fee_structure_id, period_start, period_end)` rows.
5. **Cross-workspace links are invalid.** The composite workspace/student and workspace/fee-structure foreign keys remain authoritative. See ADR 0016.
6. **Existing obligations are financial history.** Phase 4C edits and activation/deactivation never rewrite or delete materialized obligations.
7. **Every important financial mutation is audited atomically.** Audit failure rolls back the mutation.
8. **No AI or autonomous agent may mutate financial state.** Materialization is deterministic domain logic.
9. **`due_day` remains 1–28.** No schema change is made unless a future approved requirement demands end-of-month due dates with explicit clamping rules.
10. **No proration is approved.** Introducing proration requires an explicit financial decision and rounding tests.

## 5. Approved product decisions

The product owner approved the following policy for Phase 4E. These decisions are authoritative; superseding any of them requires a new ADR or an explicit amendment to this one.

| # | Decision | Approved policy |
|---|---|---|
| P1 | Period alignment | Calendar months and calendar quarters |
| P2 | Partial first/last periods | Skip partial periods; no proration or full-charge clipping |
| P3 | Quarterly due month | `due_day` in the first month of the quarter |
| P4 | Materialization horizon | Calendar period containing the workspace-local current date plus the immediately following period |
| P5 | Historical backfill | Not implemented in Phase 4E; remains an explicit future bounded workflow |
| P6 | Reactivation gaps | Do not auto-backfill; use the latest activation audit event as the local reactivation boundary |
| P7 | Custom cadence | Never automatic; return `skipped_custom` |
| P8 | Corrections | Existing obligations are immutable; no correction workflow in Phase 4E |
| P9 | "Today" timezone | Workspace `timezone`; invalid timezones fail safely |
| P10 | Materialization-run table | Not added; existing constraints, audit, and row locking are sufficient for Phase 4E |

### 5.1 Approved overlap safeguard

The database partial unique index prevents exact duplicate structured periods, but it cannot prevent different period boundaries from overlapping after a cadence edit.

For materialization, for the same `fee_structure_id`:

- An exact existing period is reported as `existing`; it is not inserted or updated.
- A non-identical overlapping period is reported as `overlap_existing`; it is not inserted.
- The rule applies regardless of the existing obligation's lifecycle (`active`, `waived`, `cancelled`).
- The existing obligation is never modified, split, prorated, or rewritten.
- The conflicting existing period is included in the materialization result so a future UI can explain it.
- Different fee structures for the same student may overlap intentionally; overlap detection is scoped to the same `fee_structure_id`.

Every future operation that creates structured obligations for a fee structure must acquire the same parent fee-structure row lock before checking overlaps and inserting. This serializes materialization against edits, activation changes, and other materialization requests.

### 5.2 Approved reactivation boundary

No activation-history table or timestamp column is added in Phase 4E. The existing append-only audit history supplies the boundary:

- While the structure is active, find the latest `fee_structure.activated` audit event for that workspace and structure, ordered by the append-only audit `sequence` (not by `created_at`).
- New activation events capture PostgreSQL `clock_timestamp()` after the fee-structure row lock, so a transaction that waited across a local date boundary records the actual activation event time rather than the transaction-start `now()`.
- Convert the event's `created_at` timestamp into the workspace timezone.
- The resulting local calendar date is the reactivation boundary.
- Automatic generation considers only complete periods whose `period_start` is on or after that boundary.
- If no activation event exists, the original `start_date` remains the eligibility boundary.
- An inactive structure generates nothing.

Example: a monthly structure reactivated on 20 February 2026 skips February because its period started before the boundary. March is the next complete eligible period. January and February are not backfilled.

Existing obligations remain payable after deactivation unless a separate authorized lifecycle operation changes them.

## 6. Recurrence alternatives and trade-offs

### A. Monthly cadence

**A1 — Calendar months (approved).**

Periods are the calendar month boundaries:

```text
[YYYY-MM-01, last day of YYYY-MM]
```

Examples:

```text
2026-01-01 → 2026-01-31
2026-02-01 → 2026-02-28
2026-03-01 → 2026-03-31
```

Advantages:

- Simple to explain and audit.
- Aligns with how tutors usually think about "January fees".
- Avoids drift: the first of every month is always a boundary.
- Leap years and month lengths are handled by the calendar, not by a shifting anchor.
- `due_day` 1–28 maps safely inside every month.

Disadvantages:

- A structure starting mid-month creates a partial first period that must be skipped, charged in full, or prorated.
- A structure that starts on the 31st can have a short first month; end-of-month month arithmetic is not needed for calendar periods.

**A2 — Rolling periods anchored to `start_date`.**

Each period starts one month after the previous period's start, with a month-end clamp where necessary.

Example with `start_date = 2026-01-10`:

```text
2026-01-10 → 2026-02-09
2026-02-10 → 2026-03-09
2026-03-10 → 2026-04-09
```

Advantages:

- Every full structure gets an immediate full-length first period.
- No "partial first month" question for a mid-month start.
- The billing cycle is anchored to the purchase/start date.

Disadvantages:

- Periods drift across calendar months and eventually across quarter/report boundaries.
- Month-end starts are ambiguous (`Jan 31 + 1 month` is not `Feb 31`); a clamping rule becomes permanent financial policy.
- "January fees" may span January and February.
- Due-day placement becomes ambiguous when the due day falls before `period_start` or after `period_end`.
- Reports and reconciliation windows become harder to explain.

**A3 — Anchor day plus calendar month.**

Store a separate billing anchor day and generate a rolling cycle while still exposing calendar-month reports. This requires a schema change and a second source of truth for the billing cycle. It is not justified for the MVP.

**Approved decision:** A1 (calendar months), with P2 resolved separately.

### B. Quarterly cadence

**B1 — Calendar quarters (approved).**

```text
Q1: 2026-01-01 → 2026-03-31
Q2: 2026-04-01 → 2026-06-30
Q3: 2026-07-01 → 2026-09-30
Q4: 2026-10-01 → 2026-12-31
```

Advantages:

- Stable, report-friendly boundaries.
- No rolling drift.
- Easy to test against leap years and quarter lengths.
- Start/end partial handling follows the same rule as monthly.

Disadvantages:

- A structure starting mid-quarter loses a partial first quarter under the approved skip policy, or requires a separate manual obligation.
- The due month is still a product choice.

**B2 — Rolling three-month periods anchored to `start_date`.**

Example with `start_date = 2026-02-15`:

```text
2026-02-15 → 2026-05-14
2026-05-15 → 2026-08-14
2026-08-15 → 2026-11-14
```

Advantages:

- Immediate full three-month period for a mid-quarter start.
- Aligns billing with the start date.

Disadvantages:

- Same drift and month-end problems as rolling monthly, amplified over three months.
- Quarterly reports and reconciliation do not align with calendar quarters.
- Due-date interpretation becomes harder when the due day falls outside the rolling period or before `start_date`.

**Approved decision:** B1 (calendar quarters).

### C. Start and end dates, partial periods, and boundaries

**C1 — Inclusive boundaries and skip partial periods (approved).**

- `period_start` and `period_end` are inclusive.
- A period is generated only if `period_start >= start_date` and (`end_date IS NULL` or `period_end <= end_date`).
- A structure starting mid-period skips that partial period.
- A structure ending mid-period skips that partial period.
- `end_date = NULL` means the structure is open-ended, subject to the materialization horizon.
- Example: start `2026-01-10`, monthly, skip January; first generated period is `2026-02-01 → 2026-02-28`.
- Example: end `2026-03-15`, monthly; March is skipped; the last generated period is February.
- Example: end `2026-03-31`, monthly; March is included because the period ends on `end_date`.

Advantages:

- Every generated obligation covers exactly one complete calendar period.
- No rounding or daily-rate policy is introduced.
- Amounts remain exact integer paise with no partial arithmetic.
- The uniqueness key is stable and easy to reason about.

Disadvantages:

- A student starting mid-month receives no automatic fee for that month.
- The product must provide a truthful empty/partial state and a future explicit ad-hoc obligation path.
- Tutors may expect a first-month charge; this is a product decision, not an engineering one.

**C2 — Full charge for a clipped partial period.**

- Clip `period_start`/`period_end` to `start_date`/`end_date` and still charge the full `amount_paise`.
- Example: start `2026-01-10`, monthly, charge `2026-01-10 → 2026-01-31` at the full monthly amount.
- Advantage: the tutor immediately sees a January obligation.
- Disadvantage: a student is charged a full month for a partial month. This is financially surprising and must be explicitly approved. It also complicates the due date, which may fall before `start_date` and would need a special rule.

**C3 — Prorate partial periods.**

- Charge `amount_paise × included_days / total_period_days`.
- Advantage: proportionally fairer.
- Disadvantages:
  - Introduces fractional paise; integer division requires a rounding rule.
  - `amount_paise` may not divide evenly by days.
  - Different rounding choices (floor, ceiling, largest remainder) produce different financial totals.
  - Leap years and month lengths change daily rates.
  - Requires a versioned proration policy, boundary tests, and probably an audit field recording the policy version.
  - Not approved by the current product specification.

**Approved decision:** C1 (skip partial periods, no proration). C2 and C3 are not approved and would require a new financial decision, and C3 a separate ADR.

### D. Due dates

**D1 — Due day inside the period's first calendar month (approved).**

- Monthly: `due_date = date(period_start.year, period_start.month, due_day)`.
- Quarterly: `due_date = date(period_start.year, period_start.month, due_day)` where `period_start` is the first day of the quarter, so the due date is in the first month of the quarter.
- Because `due_day` is 1–28, no month-end clamp is needed.
- Example: Q1 `2026-01-01 → 2026-03-31`, due day 10 → `2026-01-10`.
- Example: Q2 `2026-04-01 → 2026-06-30`, due day 10 → `2026-04-10`.

Advantages:

- Due date is always inside the generated period.
- A quarterly fee is expected at the start of the service period, consistent with a monthly due date.
- No end-of-month arithmetic.

Disadvantages:

- A tutor who expects quarterly fees at the end of the quarter would disagree; that is a product decision.
- A due date before the period start cannot occur under full-period generation, but partial-period alternatives would need a rule.

**D2 — Due day in the last month of the quarter.**

- Q1 due `2026-03-10`, Q2 due `2026-06-10`.
- Advantage: payment is expected near the end/after service.
- Disadvantage: inconsistent with monthly behavior if monthly is due early; also makes the first generated period's due date later than the service start.
- Still deterministic and inside the period.

**D3 — Due day offset after the period starts (e.g., N days after `period_start`).**

- This replaces `due_day` semantics with an offset.
- Rejected for the MVP because the schema and product language use a day-of-month field.

**Approved decision:** D1 (first month of the period).

### E. Custom cadence

**E1 — Exclude custom structures from automatic generation (approved).**

The materializer returns a structured `skipped_custom` outcome. It creates no obligation. A future explicit obligations workflow may let an authorized human choose `period_start`, `period_end`, and `due_date` for a custom structure.

**E2 — Treat custom as monthly.**

Rejected. It invents a recurrence the product explicitly says is explicitly managed, and it would make `custom` indistinguishable from `monthly`.

**E3 — Require an operator to choose a period per custom structure inside the same request.**

Viable later, but it is an explicit obligations workflow, not automatic recurrence. It needs its own UX, authorization, and audit contract.

**Approved decision:** E1. If/when manual obligations are linked to a custom structure, the existing structured partial unique index still prevents duplicate periods, and an explicit audited operation remains required.

### F. Editing fee structures

**F1 — Immutable obligations, forward-only edits (approved; consistent with Phase 4C).**

- Editing `amount_paise`, `cadence`, `due_day`, `start_date`, or `end_date` never updates existing obligations.
- The next materialization uses the current structure values.
- Changing `start_date` or `cadence` can redefine future period boundaries; the materializer must handle collisions with existing periods by treating them as already materialized rather than rewriting them.
- If a structure changes from monthly to quarterly, previously generated monthly obligations remain. New quarterly periods may overlap in time but cannot duplicate an exact structured period key; the service must report the overlap rather than delete monthly history.
- Changing `end_date` earlier does not cancel already-created future obligations. Cancellation is an explicit lifecycle operation.
- Changing the amount after a future period was generated leaves that generated amount unchanged.

Advantages:

- Financial history is stable and auditable.
- No hidden rewrite of past obligations.
- Consistent with Phase 4C and ADR 0013.

Disadvantages:

- A tutor cannot "fix" a generated amount by editing the structure; a correction workflow is required.
- Mixed monthly and quarterly obligations can coexist after a cadence change.

**F2 — Retroactively regenerate/update obligations from the current structure.**

Rejected by default. It would rewrite financial history and could invalidate existing allocations, receipts, and audit evidence. It needs a separate, explicit, audited correction/reversal design.

**F3 — Version fee structures and link obligations to a structure version.**

Viable long-term if product needs historical structure fidelity. It requires a schema change (`fee_structure_versions` or version columns). Not justified for the MVP because obligations already snapshot the amount and period.

**Approved decision:** F1.

### G. Activation and deactivation

**G1 — Lifecycle controls future generation only (approved).**

- Deactivated before the next period: no new obligations are generated.
- Deactivated after obligations exist: those obligations remain active/payable unless separately waived or cancelled.
- Reactivated: no automatic backfill of the inactive gap. Generation resumes for the current and upcoming horizon under the explicit request.
- Changing `is_active` never deletes, waives, or cancels obligations.
- Existing obligations remain visible and collectible.

Advantages:

- No surprise deletion or cancellation.
- `is_active` remains a template switch, not an implicit financial operation.
- Existing payment and audit history stay intact.

Disadvantages:

- The schema has no activation-history table or materialization watermark, so "resume from here" relies on the request's `as_of_date` and explicit windows.
- A tutor who expected a reactivation catch-up must request a backfill explicitly.

**G2 — Auto-backfill all periods between `start_date` and now on reactivation.**

Rejected. It can create a large, unexpected historical debt and cannot be reliably reconstructed from a boolean flag.

**G3 — Auto-cancel future active obligations on deactivation.**

Rejected. It silently changes financial state. Cancellation must be explicit and audited.

**Approved decision:** G1.

### H. Backfill, horizon, and repeated generation

**H1 — Bounded current-plus-next horizon for automatic runs (approved).**

- `as_of_date` is supplied by the caller or derived from the workspace timezone at the service boundary.
- An automatic run considers the calendar period containing `as_of_date` and the next calendar period.
- Periods are generated only if active, not custom, and fully inside `[start_date, end_date]`.
- Historical periods are not generated implicitly.

**H2 — Unbounded generation from `start_date` to `end_date`.**

Rejected for automatic runs. An open-ended structure could generate an unbounded or very large number of obligations, and a reactivation could silently create historical debt.

**H3 — Explicit bounded backfill request (future; not implemented in Phase 4E).**

- A separate authorized operation supplies an explicit date window or period list.
- The window is bounded by a documented maximum (to be set during implementation).
- Reusing the same request is safe because of the structured unique index.
- Backfill does not update or revive existing obligations.

**Approved decision:** H1 for automatic runs. H3 remains a future, separate, explicit backfill workflow and is not implemented in Phase 4E.

## 7. Approved coherent default policy

The following policy is approved and authoritative for Phase 4E:

1. Monthly periods are calendar months; quarterly periods are calendar quarters.
2. Period boundaries are inclusive.
3. Only complete periods fully contained in `[start_date, end_date]` are auto-materialized. Partial first/last periods are skipped. No proration is performed.
4. Monthly due dates use `due_day` in the period's month. Quarterly due dates use `due_day` in the first month of the quarter.
5. `custom` structures are excluded from automatic generation and require a future explicit obligations workflow.
6. Automatic runs generate the current calendar period plus the next calendar period, using an `as_of_date` derived in the workspace timezone.
7. Historical backfill is explicit, bounded, authorized, and idempotent.
8. Editing or deactivating a structure never rewrites existing obligations. Reactivation does not auto-backfill inactive gaps.
9. Each generated obligation snapshots the structure's current `amount_paise` and stores the computed `period_start`, `period_end`, and `due_date`.
10. The database's structured partial unique index is the final duplicate guarantee.
11. Generation locks the fee-structure row, inserts with conflict handling, audits only actual inserts, and commits or rolls back as one transaction.
12. Settlement remains derived; no settlement column is written.

## 8. Worked examples

Assume workspace timezone `Asia/Kolkata` and an active structure unless stated otherwise. Dates are calendar dates.

### 8.1 Monthly, start on the first

Structure:

```text
cadence = monthly
start_date = 2026-01-01
end_date = null
due_day = 5
amount_paise = 450000
as_of_date = 2026-01-15
```

Approved periods:

| Period | Due date | Amount |
|---|---|---|
| 2026-01-01 → 2026-01-31 | 2026-01-05 | 450000 |
| 2026-02-01 → 2026-02-28 | 2026-02-05 | 450000 |

The current period is January; the next is February.

### 8.2 Monthly, start mid-period

Structure:

```text
cadence = monthly
start_date = 2026-01-10
end_date = null
due_day = 5
as_of_date = 2026-01-15
```

Approved policy:

- January `2026-01-01 → 2026-01-31` is partial and is **skipped**.
- February `2026-02-01 → 2026-02-28` is full and is generated with due date `2026-02-05`.
- The next period March `2026-03-01 → 2026-03-31` is not generated by this run because the horizon is current + next; it becomes eligible in the next automatic run.

Under alternative C2 (full charge for clipped partials), January would be `2026-01-10 → 2026-01-31` at 450000, but its `due_day` of 5 is before `start_date`, forcing an additional due-date rule. Under C3 (proration), January would require a daily-rate and rounding policy. Neither is approved here.

### 8.3 Monthly, end mid-period

Structure:

```text
cadence = monthly
start_date = 2025-12-01
end_date = 2026-03-15
due_day = 5
as_of_date = 2026-03-01
```

Approved policy:

- December, January, and February are full periods and eligible.
- March `2026-03-01 → 2026-03-31` is partial because `period_end > end_date`; it is skipped.
- The current March run generates no new period under the approved policy. The last eligible period is February.
- If an explicit March partial fee is desired, it must use a separate approved partial/ad-hoc workflow.

If `end_date` were `2026-03-31`, March would be included because the period end equals `end_date`.

### 8.4 Quarterly, start on the first

Structure:

```text
cadence = quarterly
start_date = 2026-01-01
end_date = null
due_day = 10
as_of_date = 2026-02-15
```

Approved periods:

| Period | Due date | Amount |
|---|---|---|
| 2026-01-01 → 2026-03-31 | 2026-01-10 | 900000 (example) |
| 2026-04-01 → 2026-06-30 | 2026-04-10 | 900000 (example) |

The current quarter is Q1; the next is Q2. The due date uses the first month of each quarter.

Under alternative D2, Q1 would be due `2026-03-10` and Q2 `2026-06-10`. That is also deterministic but changes when the tutor expects payment.

### 8.5 Quarterly, start mid-quarter

Structure:

```text
cadence = quarterly
start_date = 2026-02-15
end_date = null
due_day = 10
as_of_date = 2026-02-20
```

Approved policy:

- Q1 `2026-01-01 → 2026-03-31` is partial and is skipped.
- Q2 `2026-04-01 → 2026-06-30` is full and is generated with due date `2026-04-10`.
- The Q1 partial period requires an explicit ad-hoc/partial decision if the product wants to charge it.

### 8.6 Custom cadence

Structure:

```text
cadence = custom
start_date = 2026-01-01
end_date = null
due_day = 5
as_of_date = 2026-02-15
```

Approved policy:

- Automatic materialization returns `skipped_custom` and inserts nothing.
- A future explicit obligations workflow may create an obligation such as `2026-01-15 → 2026-02-14`, due `2026-01-20`, with the structure's amount or an explicitly entered amount.
- The structured unique index still prevents a duplicate period for that structure.

### 8.7 Idempotent rerun

A first run inserts two obligations and writes two audit events. The same run is retried with the same `as_of_date` and period window:

- The period keys already exist.
- `INSERT ... ON CONFLICT DO NOTHING` inserts zero rows.
- No new audit events are written.
- The result reports `inserted = 0`, `existing = 2`.

### 8.8 Existing obligation with a different amount

An obligation exists for `2026-01-01 → 2026-01-31` at 450000. The structure is later edited to 500000, and materialization is retried:

- The existing obligation remains 450000.
- No update is performed.
- The result reports the period as already materialized.
- A future period, for example February, is generated at the current 500000 snapshot.

An explicit correction workflow is required if 450000 is genuinely wrong.

### 8.9 Existing waived or cancelled obligation

An obligation exists for February and is `waived`. Materialization is retried:

- The unique index still treats the period as occupied.
- No new active obligation is inserted.
- The waived row is not revived or modified.
- Reactivating a fee for the period requires a separate explicit lifecycle decision.

## 9. Implementation contract

Phase 4E implements this contract for user-triggered automatic materialization. Historical backfill, worker/scheduler execution, lifecycle mutations, and frontend integration remain out of scope.

### 9.1 Service boundary

The `fees` domain service exposes a deterministic materialization operation. It does not live in a router and does not depend on AI.

Phase 4E inputs:

- `workspace_id` (server-derived from authorization, never trusted from a client body);
- `fee_structure_id`;
- `as_of_date`, derived at the service boundary from the authorized workspace timezone;
- actor context: an authenticated user with `MANAGE_FEES`.

Future extensions may add an explicit bounded backfill window, an idempotency key, or a system/worker actor with workspace context.

The service returns a structured result:

- inserted obligation IDs and safe period/amount details;
- skipped reason (`inactive` or `custom`);
- partial periods with their candidate start/end dates and a `partial_start`, `partial_end`, or `partial_start_and_end` reason;
- existing exact period keys;
- conflicting existing periods for overlaps;
- summary counts;
- period calculation policy version.

### 9.2 Deterministic period calculation

Period calculation should be a pure function:

```text
candidate_periods(structure, as_of_date, window) → ordered periods
```

Properties:

- No database reads, no clock access inside the pure calculation.
- Calendar-aligned monthly/quarterly boundaries.
- Inclusive start and end.
- Full-period containment against `start_date`/`end_date`.
- A stable ordering by `period_start`, then `period_end`.
- No gaps or overlaps within a single cadence.
- Leap years, 28/29/30/31-day months, and year boundaries tested explicitly.
- A documented policy version for audit and regression tests.

### 9.3 Transaction and locking

Transaction shape:

1. Open a transaction with transaction-local workspace context and the appropriate actor context.
2. Select the fee structure **for update** (`SELECT ... FOR UPDATE`) so concurrent edits, activation changes, and materialization serialize on the same template.
3. Re-check `is_active` and cadence from the locked row; composite workspace/student and workspace/structure foreign keys preserve the relationships.
4. Compute candidate periods from the locked snapshot.
5. Insert eligible obligations in one bounded batch with conflict handling.
6. Append audit events for actually inserted rows. For a `fee_structure.activated` transition, use the database `clock_timestamp()` captured after the row lock as the audit event timestamp; order activation history by audit `sequence`.
7. Commit once.

If audit insertion fails, the entire transaction rolls back. If the batch is too large, the implementation must define a bounded batch size and preserve idempotency across batches; it must not silently leave a request half-applied without reporting it.

### 9.4 Idempotent insertion

Use the existing structured partial unique index as the final guard:

```text
(workspace_id, student_id, fee_structure_id, period_start, period_end)
WHERE fee_structure_id IS NOT NULL
```

Insertion options:

- PostgreSQL `INSERT ... ON CONFLICT DO NOTHING RETURNING id`, or
- a per-row savepoint catching `IntegrityError` for the specific unique constraint.

Do not replace this with an application-only "select then insert" check. Two concurrent workers can both pass an application check; the database must arbitrate.

For API-triggered requests, `idempotency_keys` may additionally return the stored response for the same key and reject a different request hash. The database uniqueness remains authoritative even after an idempotency key expires.

### 9.5 Amount snapshot and relationships

Every generated obligation:

- uses `structure.workspace_id` for `workspace_id`;
- uses `structure.student_id` for `student_id`;
- uses `structure.id` for `fee_structure_id`;
- copies `amount_paise` from the structure at generation time;
- stores the computed period and due date;
- sets `lifecycle_status = 'active'`;
- leaves `waived_reason` null.

No rupee conversion, float arithmetic, or client-supplied amount is accepted. Composite foreign keys keep student and structure in the same workspace.

### 9.6 Inactive and custom structures

- `is_active = false`: insert nothing; return an `inactive` skip reason. Do not touch existing obligations.
- `cadence = 'custom'`: insert nothing; return `skipped_custom`. Do not invent periods.
- A future explicit custom/manual workflow must use an audited operation and the same database uniqueness guarantees.

### 9.7 Audit

Audit action: `fee_obligation.materialized` with:

- `entity_type = 'fee_obligation'`;
- `entity_id =` the inserted obligation ID;
- `after_state` containing safe values: `fee_structure_id`, `student_id` only if policy allows, `period_start`, `period_end`, `due_date`, `amount_paise`, `lifecycle_status = active`;
- `metadata` containing the period policy version, trigger (`automatic`/`backfill`), and a materialization request identifier;
- actor type `user` for an authorized manual backfill, or `system`/`worker` with no user ID for scheduled generation.

Privacy rule: do **not** include student name, phone, email, guardian, or notes. A student UUID may be included only if existing logging/audit policy treats IDs as safe metadata; the safer default is to include `fee_structure_id` and omit student PII entirely.

Audit only rows that were actually inserted. Retries that insert nothing must not create duplicate audit events. Audit failure rolls back the inserts.

### 9.8 Settlement

Materialization writes only lifecycle `active`. It never writes `paid`, `partially_paid`, or `pending` to the obligation table. Settlement continues to be derived from posted allocations through `fee_obligation_balances`.

### 9.9 No background infrastructure in this milestone

No worker, queue, scheduler, Kafka, Valkey, or new service is introduced here. A future scheduler or worker would require its own deployment/security decision and must use workspace-scoped context and RLS-compatible roles. Manual and API-triggered materialization must remain functional without a worker.

## 10. Test matrix

### 10.1 Pure period-calculation tests

- Monthly start on the first; monthly start mid-month.
- Monthly end on a month boundary; monthly end mid-month.
- Monthly periods across December→January.
- February in a common year and a leap year.
- `due_day` values 1, 28, and rejected 0/29.
- Quarterly start on the first; quarterly start mid-quarter.
- Quarterly end on a quarter boundary; quarterly end mid-quarter.
- All four calendar quarters and a year boundary.
- `end_date = null`.
- `end_date = start_date` when both fall inside a full period, and when they do not.
- No gaps or overlaps in a generated sequence.
- Partial periods skipped under the approved policy, with explicit `partial_start`, `partial_end`, and combined reasons.
- Custom cadence returns no periods and no partial explanations.
- Workspace-timezone `as_of_date` behavior around midnight/UTC boundaries.

### 10.2 Integration tests against PostgreSQL

- Generate current and next periods; list and read obligations.
- Rerun the same request: zero inserts, zero new audit events.
- Two independent concurrent transactions: one insert set, one audit set, no duplicate rows.
- Concurrent materialization and fee-structure edit: deterministic snapshot and no rewritten obligations.
- Activation ordering uses audit sequence even when `created_at` timestamps disagree.
- Activation timestamps captured after a row lock across a workspace-local date boundary resolve to the correct local date.
- Existing waived or cancelled period: not duplicated, not revived.
- Existing obligation with a different amount: not updated.
- Inactive structure: no inserts.
- Custom structure: no inserts.
- Explicit bounded backfill: only the requested periods.
- Backfill window outside `start_date`/`end_date`: no inserts.
- Audit failure rolls back all inserts and audit rows.
- Settlement view shows derived status only; no stored settlement column is written.
- Composite FK rejects a cross-workspace student/structure pair.
- RLS as `dueboard_app` with matching, missing, and foreign workspace context.
- Runtime role is non-superuser and `NOBYPASSRLS`.
- Amount boundary snapshots: 1 paise and BIGINT maximum.
- Rollback after a mid-batch failure leaves no partial obligations or audit rows (or, if batching is explicit, retry completes idempotently and reports partial progress).
- Idempotency-key reuse returns the stored result; a different request hash conflicts.
- No student PII in audit records or structured results.

### 10.3 API and authorization tests when an endpoint exists

- Owner/admin/tutor may trigger materialization; viewer cannot.
- Unauthenticated and demo-token requests rejected.
- Forged workspace IDs cannot authorize.
- Foreign-workspace fee-structure IDs return non-enumerating 404s.
- Missing/invalid `as_of_date`, window, or idempotency key rejected safely.
- Response contains only server-derived period/amount data.

### 10.4 Regression and policy tests

- A stored period-policy version is asserted in audit and result metadata.
- A changed policy requires a new version and new regression fixtures.
- Mixed monthly→quarterly edits leave old obligations intact and report overlaps.
- Deactivation after generation leaves existing obligations payable.
- Reactivation does not auto-backfill without an explicit request.

## 11. Security, audit, and tenant-isolation implications

- **No client authority over financial fields.** Amount, period, due date, and workspace are derived from stored structure data and server context.
- **RLS and composite foreign keys remain authoritative.** Generation must use the same workspace ID for structure, student, and obligation writes; the database rejects mismatches.
- **No service-role bypass.** The Phase 4E endpoint uses the normal request-scoped app role. A future worker must use a dedicated, RLS-compatible role and workspace context; it must not use a superuser or service-role credential to bypass tenant isolation.
- **System actor context.** `record_audit_event()` supports a `system`/`worker` actor without `actor_user_id`, but still requires transaction-local workspace context. Audit cannot be written into a different workspace.
- **Atomic audit.** Inserts and audit events share one transaction. Audit failure rolls back the financial write.
- **Duplicate prevention is database-enforced.** The partial unique index survives application bugs, retries, and concurrent workers.
- **No PII in logs or audit metadata.** Do not include student contact details, guardian names, notes, or free-text descriptions. Use stable IDs and safe period/amount metadata.
- **Bounded work.** Horizon and backfill bounds protect the database from accidental mass generation and denial-of-service through repeated requests.
- **No AI.** Materialization is deterministic and cannot be invoked by an AI tool. AI may explain or summarize read-only data in later phases but cannot generate obligations.
- **Immutable financial history.** Existing obligations and allocations are not rewritten. Corrections and cancellations are future explicit audited operations.

## 12. Consequences

### Positive

- A single, testable recurrence policy prevents divergent financial records.
- Calendar alignment simplifies reporting, reconciliation windows, and user explanation.
- Database uniqueness makes retries and concurrent workers safe.
- Forward-only edits protect existing allocations, receipts, and audit history.
- No proration avoids rounding disputes in the first implementation.
- Custom cadence remains honest: no fabricated schedule.

### Negative

- Mid-period starts and ends produce no automatic partial-period obligation under the approved default.
- Quarterly due-date placement is an explicit product choice and may surprise users who expect end-of-quarter billing.
- There is no activation-history or materialization-watermark table; explicit backfill is required to fill inactive gaps.
- Mixed cadence edits can leave obligations of different period shapes in the same structure history.
- A future correction workflow is still required for genuinely wrong amounts.

### Mitigations

- Show a clear empty/partial state in the future UI instead of fabricating a fee.
- Document the approved recurrence policy in-product and in the fee-structure form.
- Add explicit bounded backfill with preview and audit.
- Add an audited correction/cancellation workflow in a later milestone.
- Use the test matrix and policy version to prevent silent behavior changes.

## 13. Migration and implementation impact

- **Phase 4E:** no migration or model change. The implementation uses the existing `fee_obligations` columns, constraints, composite foreign keys, and structured partial unique index. It adds a domain service, pure period calculator, and authenticated API endpoint only.
- **Future extensions:** likely no schema change is required for the approved policy. The existing `fee_obligations` columns, checks, composite foreign keys, and structured partial unique index are sufficient.
- A future materialization-run/watermark table may be justified for observability or scheduler coordination, but it is not required by this ADR and would need its own migration/design review.
- Any change to period boundaries, partial-period treatment, due-date interpretation, or proration must bump a period-policy version and add regression tests.

## 14. Alternatives considered at the policy level

- **Rolling periods only:** rejected as the default because of drift, month-end ambiguity, and reporting mismatch.
- **Proration by default:** rejected for the MVP because of integer-paise rounding and product ambiguity.
- **Automatic backfill on activation/reactivation:** rejected because it can create unexpected historical debt and cannot be reconstructed from a boolean flag.
- **Application-only idempotency checks:** rejected; they cannot survive concurrency.
- **Storing settlement state during materialization:** rejected by ADR 0013.
- **Treating custom cadence as monthly:** rejected; it violates the documented distinction.
- **Retroactively rewriting obligations on structure edit:** rejected; it destroys financial history.
- **AI-generated schedules:** rejected; recurrence must be deterministic domain logic.

## 15. Follow-ups

1. Product defines the explicit partial/ad-hoc and custom-obligation workflows.
2. A later ADR defines any correction, waiver, or cancellation workflow that changes an existing obligation.
3. Historical backfill remains a separate, explicit, bounded workflow.
4. If a scheduler/worker is introduced, a separate deployment and security review defines its role, context, and observability.

Phase 4E implements the approved automatic materialization, overlap safeguard, and reactivation boundary. Historical backfill, lifecycle mutations, payments, and frontend work remain unimplemented.
