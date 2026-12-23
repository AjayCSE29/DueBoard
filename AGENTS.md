# AGENTS.md — Permanent engineering instructions for DueBoard

This file is the standing contract for every engineer and coding agent working in this repository. Read it before changing code. It is intentionally durable: milestone plans live in `docs/ROADMAP.md`, while the rules below do not change without an explicit decision record.

## 1. Product truth

DueBoard is a fee-record and reconciliation tool for Indian tutors. It is **not** a payment processor, bank integration, student ERP, or accounting system.

- A statement transaction is imported evidence. It is not a payment until an authorized human confirms the match.
- AI may interpret, explain, and draft. AI is never the source of financial truth and never mutates financial state.
- Never claim a reminder was delivered unless a real provider confirms delivery. A prefilled `wa.me` link means the tutor opened WhatsApp, nothing more.
- Never represent synthetic demo data or a seeded payment as a real transaction. Demo workspaces must be labelled and isolated.
- If a feature does not work, document it as unimplemented. Do not describe plans as shipped.

## 2. Financial invariants (non-negotiable)

1. Store money as integer paise (`BIGINT`). Never use floats, `REAL`, `DOUBLE PRECISION`, or JSON numbers for authoritative amounts.
2. All financial calculations are deterministic, versioned where relevant, and unit-tested at boundaries (0, 1 paise, exact balance, negative input, overflow-adjacent values).
3. A reconciliation suggestion never changes payment or obligation status. Only a human confirmation does.
4. Confirm/reject operations are idempotent and atomic.
5. Confirming a payment creates exactly one allocation and one audit event in the same database transaction; receipt issuance is derived from confirmed allocation state.
6. Every important financial mutation appends an audit record. Corrections and reversals append new records; do not silently rewrite history.
7. Imported statement rows stay distinct from confirmed payment allocations.
8. Re-importing the same statement must not silently create duplicate transactions.
9. Every business row is scoped to a workspace. Authorization is derived server-side from the verified identity and membership.
10. Never trust a client-supplied workspace ID, role, amount, status, or identity claim.

## 3. Security rules

- Verify Supabase access tokens server-side (JWKS signature, `iss`, `aud`, `exp`, algorithm allow-list). Do not decode-and-trust.
- Resolve workspace membership from the database on every request. Path/body/header workspace IDs are requests, never authorization.
- RLS is defense in depth; the API authorization layer is authoritative. Request-scoped DB sessions must set the workspace/user context used by RLS policies.
- Service-role credentials, provider keys, and private signing material exist only in server/CI secret stores. Never in frontend bundles, committed files, logs, error messages, or docs.
- Treat CSV cells and uploaded text as untrusted. Guard against formula injection on export, path traversal, decompression bombs, oversized uploads, and malformed encodings.
- Send the minimum necessary context to the AI provider. Do not send phone numbers, full statements, or unnecessary student PII.
- Log metadata, not payloads: no tokens, prompts, statements, phone numbers, or transaction references in application logs.
- New dependency, auth change, or infrastructure component requires a documented reason and a security review.

## 4. Scope discipline

MVP scope is defined in `docs/PRODUCT_SPEC.md`. Do not add the following without a written decision record justifying the concrete need:

- microservices or separate services beyond the API and worker;
- Kubernetes, Kafka, Valkey/Redis, vector databases, or embeddings;
- real-time WebSockets;
- payment gateways or any movement of funds;
- multi-currency, tax filing, or formal accounting claims;
- complex multi-agent frameworks or autonomous AI write access.

The public demo must remain functional without homelab infrastructure.

## 5. Engineering workflow

Work one roadmap milestone at a time.

For every milestone:

1. Read the relevant code, docs, and existing conventions.
2. Write down the milestone's acceptance criteria in the roadmap/issue before implementation.
3. Implement real code. No fake data paths, no placeholder logic presented as complete.
4. Add tests for normal, boundary, failure, authorization, and idempotency behavior that applies.
5. Run the actual checks: formatter, linter, type checker, tests, build. Observe results.
6. Fix failures. Never skip, weaken, or delete a valid test, strictness setting, or validation to get green.
7. Review your own diff for correctness, security, and tenant isolation.
8. Update documentation and mark roadmap status truthfully.
9. Commit with a focused message. Push only after checks pass.

Do not leave `main` broken. If a milestone cannot complete, keep the repository in its last working state and document the blocker.

## 6. Code conventions

These are binding once Phase 1 creates the projects:

- **Backend:** Python 3.13, full type hints on public functions, Pydantic v2 at all boundaries, SQLAlchemy 2 typed ORM, Alembic for every schema change. Format/lint with Ruff; type-check with mypy or pyright (choose one in Phase 1 and keep it strict). No business logic in routers.
- **Frontend:** React 19 function components, strict TypeScript (`strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes` if practical), Vite, Tailwind CSS 4 through `@tailwindcss/vite`. Accessible native controls, labeled forms, keyboard navigation, visible focus. No `any` without a documented reason.
- **Domain boundaries:** keep modules explicit (`identity`, `students`, `fees`, `payments`, `imports`, `reconciliation`, `notifications`, `reporting`, `audit`, `ai`). Depend through service interfaces, not cross-module SQL shortcuts.
- **Database:** UTC timestamps (`timestamptz`), integer paise, explicit constraints and indexes, migrations reversible where practical. No schema changes outside Alembic.
- **API:** versioned under `/api/v1`, Pydantic request/response schemas, consistent error envelope, pagination on lists, idempotency keys on confirmations and commits.
- **Tests:** deterministic and offline by default. AI and external providers are mocked or recorded; no test requires a live provider.
- **Comments:** explain non-obvious constraints, not restatements of code. No commented-out dead code.

## 7. UI direction

Warm off-white `#FAFAF5` background, white surfaces, forest-green `#2E7D32` accent, charcoal `#333333` text, subtle neutral borders, 6–10px radii. Dense but readable financial tables. Strong hierarchy for outstanding and payment status. No gradient/glassmorphism decoration, no generic AI-dashboard tropes, no excessive cards.

Navigation:
- Desktop: Overview, Students, Fee Ledger, Reconciliation, Reminders, Reports, Settings.
- Mobile: Overview, Students, Reconcile, More (Fee Ledger, Reminders, Reports, Settings).

Test layouts at 360px, 390px, and desktop. Monetary values and statuses must remain legible and correctly formatted (INR, grouping, paise where appropriate) at every width.

## 8. Documentation duties

Update the relevant document in the same milestone that changes behavior:

- `docs/PRODUCT_SPEC.md` — scope and requirements.
- `docs/ARCHITECTURE.md` — structure and data flow.
- `docs/DATA_MODEL.md` — schema and invariants.
- `docs/SECURITY.md` — controls and threat model.
- `docs/TESTING.md` — test strategy and evidence.
- `docs/ROADMAP.md` — status only after verification.
- `docs/DECISIONS/` — any architectural choice that is costly to reverse.

## 9. Secrets and environment

- `.env` and real credentials are never committed. `.env.example` contains placeholders only.
- Frontend environment variables must be public by definition (`VITE_*`). Never put service-role or AI keys in `VITE_*`.
- Production secrets are configured in Vercel/Railway/Supabase secret stores. Rotate immediately if exposure is suspected.

## 10. Definition of done for any milestone

A milestone is done only when:

- acceptance criteria are met by working code;
- required tests exist and were executed successfully;
- lint, type checks, and builds pass;
- authorization and financial invariants relevant to the change are verified;
- docs and roadmap reflect reality;
- the change is committed and, when requested, pushed.

Never report success you did not observe.
