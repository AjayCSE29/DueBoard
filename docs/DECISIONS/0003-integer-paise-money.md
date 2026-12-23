# ADR 0003 — Money as integer paise

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0007

## Context

DueBoard records INR fees and payments. Binary floating point produces incorrect totals and comparison failures (for example, 0.1 + 0.2). Financial correctness is a core product promise, and reconciliation compares exact amounts. The system does not need sub-paise precision or multi-currency conversion in the MVP.

## Decision

Store and compute all authoritative money as **integer paise** using PostgreSQL `BIGINT` and Python `int`. Column names end in `_paise`. API schemas accept and return integer paise; they do not accept floats. Display formatting to INR happens only at the presentation boundary, with a centralized tested formatter. JSON amounts are integers, never decimal strings or floating numbers.

## Consequences

### Positive

- Exact addition, subtraction, and equality; no rounding drift.
- Deterministic reconciliation and tests at boundaries (0, 1 paise, exact balance, large values).
- Simple database constraints (`CHECK (amount_paise > 0)` where required).

### Negative

- Every integration and UI must format explicitly.
- CSV imports must parse decimal rupee strings carefully and reject malformed values.
- Future multi-currency or fractional units would need a deliberate schema change.

### Mitigations

- One parsing helper with tests for Indian formatting, commas, whitespace, negatives, and malformed input.
- One formatting helper with tests for grouping and paise display.
- Schema and API tests reject floats and non-integer values.
- Overflow-adjacent tests guard sums; `BIGINT` is far beyond realistic fee totals but is still validated.

## Alternatives considered

- **`NUMERIC`/`DECIMAL`:** exact and viable, but the directive mandates integer paise and integer arithmetic is simpler to reason about in code.
- **Minor units per currency with a currency code:** unnecessary for INR-only MVP; the `currency` column stays fixed to INR.
- **Floats:** rejected outright.

## Follow-ups

- Phase 1 establishes the shared formatter/parser and its tests.
- Phase 4/5 enforce constraints and test allocation sums.
