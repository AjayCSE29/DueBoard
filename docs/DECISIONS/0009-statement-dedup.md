# ADR 0009 — Statement dedupe by file checksum and row fingerprints

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0007

## Context

Re-importing the same bank/UPI statement must not silently duplicate transactions. A naive unique constraint on date/amount/description would also discard legitimate distinct transactions (for example, two identical ₹500 fees on the same day). Duplicate handling must prevent obvious duplication without destroying valid evidence.

## Decision

Use two complementary mechanisms:

1. **File-level checksum.** `statement_imports.file_sha256` is unique per workspace. Re-uploading the identical file returns the existing import or a conflict; no new transactions are created.
2. **Row fingerprints.** Each statement-origin transaction stores a SHA-256 fingerprint of normalized fields (date, amount, direction, reference, description). Fingerprints are indexed, and rows matching an existing row are flagged with `duplicate_of_transaction_id` for review rather than silently deleted. Within-file duplicates are flagged during preview. Manually recorded payments have no fingerprint and are not treated as statement duplicates.

A blanket unique constraint on the fingerprint is intentionally **not** used, because it cannot distinguish a true duplicate from two legitimate identical transactions. The human review step resolves ambiguous cases; confirmation remains subject to the one-allocation-per-transaction constraint.

## Consequences

### Positive

- Exact re-imports are blocked deterministically.
- Overlapping imports surface probable duplicates without data loss.
- Legitimate same-amount transactions are preserved.
- Duplicate state is visible and auditable.

### Negative

- Fingerprint collisions/near-duplicates require review rather than automatic resolution.
- Import UX must explain flagged rows clearly.
- File checksum does not help when the same statement is re-exported with different formatting.

### Mitigations

- Preview shows duplicate flags and counts before commit.
- Committed duplicates remain unallocated and cannot be confirmed twice.
- Tests cover same-file re-import, overlapping rows, and legitimate identical rows.
- Later matchers may improve normalization without changing the safety rule.

## Alternatives considered

- **Unique fingerprint constraint:** rejected; risks silent financial data loss.
- **No dedupe:** rejected; violates the duplicate-import invariant.
- **Content-only dedupe by amount/date:** rejected; too coarse for real statements.

## Follow-ups

- Phase 5 implements checksum, fingerprinting, preview flags, and tests.
- Publish supported CSV mapping and normalization rules in the import documentation.
