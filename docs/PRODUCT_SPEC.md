# DueBoard — Product Specification

**Version:** 0.3 (Phase 3)
**Status:** Approved planning baseline; no application behavior is implemented yet.
**Source of truth for scope:** this document and [`ROADMAP.md`](ROADMAP.md).

## 1. Problem

Independent tutors and small tuition businesses in India typically track fees in notebooks, spreadsheets, or chat threads. Payments arrive through UPI and bank transfers whose statement descriptions rarely contain a usable student identifier. The recurring operational pain is not creating an invoice; it is answering:

- Which fees are due this month?
- Did this ₹4,500 credit belong to Aarav, Isha, or a parent paying two months at once?
- Which transactions are still unmatched?
- Who should be reminded, and for how much?

Existing tools often force a full school-ERP workflow or assume an integrated payment gateway. DueBoard focuses on the reconciliation gap between expected fees and actual bank/UPI evidence, while keeping the tutor in control of every financial confirmation.

## 2. Goals and non-goals

### Goals

1. Produce a trustworthy fee ledger from simple student and fee records.
2. Import statement CSVs safely, with duplicate detection and a reviewable preview.
3. Propose deterministic, evidence-backed payment matches without changing financial state.
4. Require an authorized human to confirm or reject a match.
5. Generate receipts only from confirmed allocations.
6. Prepare reminders without claiming delivery.
7. Preserve an append-only audit history of financial actions.
8. Provide a polished, responsive experience on 360px mobile and desktop.
9. Run a fully synthetic, clearly labelled demo without real personal data.

### Non-goals

- Processing payments, holding funds, or integrating a payment gateway.
- Reading UPI PINs, card numbers, net-banking credentials, or SMS.
- Automatically confirming a payment from a screenshot, statement row, or AI answer.
- Full ERP features: attendance, exams, homework, timetables, parent chat.
- Automated WhatsApp Business API delivery claims in the MVP.
- Multi-currency accounting, tax filing, or formal bookkeeping guarantees.
- Real-time collaboration over WebSockets.
- AI autonomy over financial state.

## 3. Users

| Persona | Context | Primary needs |
|---|---|---|
| Independent tutor (primary) | 10–80 students, collects monthly fees by UPI/bank | Know who owes what; reconcile a monthly statement quickly |
| Small tuition operator | 2–5 tutors, shared administration | Workspace separation, multiple members, consistent records |
| Demo evaluator | Judge, reviewer, prospective user | Understand the workflow in under two minutes with synthetic data |

### Roles

| Role | Capabilities | Explicit limits |
|---|---|---|
| `owner` | Full workspace access, settings, membership management, all business workflows, audit | Workspace must retain at least one owner |
| `admin` | Manage students, fees, imports, reconciliation, reminders; read reports and audit; read the member list | Cannot change workspace settings; cannot add, remove, promote or demote members; cannot use AI-management capability |
| `tutor` | Manage students/fees/imports/reconciliation/reminders | Cannot change settings or memberships; no audit-list or member-list access by default |
| `viewer` | Read-only ledger, reconciliation, reports and audit history | No mutations of any kind |

Roles are enforced server-side from membership records, not from the client. Admin member-list visibility is read-only and separate from membership management. Only an owner can invite, remove, promote or demote members. Replacing a role or workspace ID in a request never changes the authenticated actor's role.

## 4. Core journeys

### Journey A — Demo

**Phase 3 status: blocked.** The backend hides the synthetic demo workspace from ordinary tenant access and exposes no safe public demo authorization boundary. The frontend shows an explicit demo-unavailable notice instead of bypassing RLS or fabricating a session. ADR 0019 proposes a per-session, server-issued demo boundary; it is **not implemented**, and the full confirmation/receipt journey depends on Phase 5/7 APIs. This acceptance criterion is not complete.

1. Visitor opens the app and selects **Try demo workspace**.
2. A synthetic workspace loads with clearly labelled fictional students, obligations, and statement rows.
3. A banner states that all data is fictional and resettable.
4. The visitor runs the sample reconciliation, confirms one suggested match, sees the outstanding balance update, and previews a receipt.
5. Demo actions are isolated to the demo workspace and never touch real tenant data.

### Journey B — Set up students and fees

1. Tutor signs in with Supabase Auth.
2. Tutor creates or joins a workspace.
3. Tutor adds students individually or imports a CSV with preview and validation.
4. Tutor defines a recurring fee structure per student (amount in paise, cadence, due day).
5. DueBoard materializes fee obligations for the current and upcoming periods.

### Journey C — Import a statement

1. Tutor uploads a bank/UPI CSV.
2. Backend validates size, type, encoding, headers, row count, and required columns.
3. Backend normalizes dates, amounts, directions, references, and descriptions.
4. Duplicate rows and previously imported statements are detected and reported.
5. Tutor reviews a preview with valid rows, warnings, and rejected rows before committing.

### Journey D — Reconcile

1. Deterministic matching combines exact reference, amount, date window, and normalized name similarity.
2. Each transaction receives zero or more candidates with transparent signals and a versioned score.
3. High-confidence candidates are shown for review; ambiguous candidates are flagged `needs_review`.
4. The Reconciliation Assistant may explain evidence and missing evidence; it cannot change status.
5. Tutor confirms or rejects a candidate.
6. Confirmation atomically creates one allocation, one audit event, and updates obligation state; repeated requests are idempotent.
7. Rejection records the decision in the audit trail without altering the obligation.

### Journey E — Receipt and reminder

1. Receipts are derived only from confirmed allocations.
2. Tutor opens a reminder draft for an outstanding obligation.
3. The draft uses approved fields only; the tutor edits and approves it.
4. **Open WhatsApp** creates a prefilled `wa.me` link. DueBoard records that the tutor opened the link, never that a message was delivered.
5. Tutor may record a manual payment or later reconcile a statement row.

## 5. Functional requirements

Requirement IDs are stable and referenced by the roadmap and tests. Priority: **P0** required for the credible MVP, **P1** after P0 is stable, **P2** deferred.

### 5.1 Workspaces and identity

| ID | Pri | Requirement |
|---|---|---|
| FR-AUTH-01 | P0 | Verify Supabase access tokens server-side via JWKS with signature, issuer, audience, expiry, and algorithm allow-list checks. |
| FR-AUTH-02 | P0 | Resolve workspace membership from the database on every request; client-supplied workspace IDs are requests, never authorization. |
| FR-AUTH-03 | P0 | Support `owner`, `admin`, `tutor`, and `viewer` roles with explicit capability checks. |
| FR-AUTH-04 | P0 | Prevent any cross-workspace read or mutation, enforced in the API and verified at the RLS layer. |
| FR-AUTH-05 | P1 | Allow an owner to invite, remove, promote or demote members; admins may read the member list but cannot mutate it. |
| FR-DEMO-01 | P0 | Provide a synthetic demo workspace that is labelled, isolated, and resettable. |
| FR-DEMO-02 | P0 | Demo data must be visibly fictional and must never be presented as a real transaction. |

### 5.2 Students and fees

| ID | Pri | Requirement |
|---|---|---|
| FR-STU-01 | P0 | Create, list, search, view, edit, and archive students within a workspace. |
| FR-STU-02 | P0 | Store optional contact data with validation; never expose it unnecessarily. |
| FR-FEE-01 | P0 | Define a recurring fee structure per student: amount in integer paise, cadence, due day, start date, active flag. |
| FR-FEE-02 | P0 | Materialize fee obligations with period, amount, due date, and status. |
| FR-FEE-03 | P0 | Persist obligation lifecycle `active`, `waived`, `cancelled`; derive settlement `pending`, `partially_paid`, `paid` from posted allocations via the `fee_obligation_balances` view. |
| FR-FEE-04 | P0 | Show outstanding, collected, and overdue totals derived deterministically from posted allocations; never store a duplicate settlement status. |
| FR-FEE-05 | P0 | Allow an authorized user to waive or cancel an obligation with an audit record. |
| FR-IMP-01 | P1 | Preview and commit a student/fee CSV import with validation and duplicate handling. |
| FR-IMP-02 | P1 | Optionally use AI intake for genuinely unstructured text, always behind preview and human confirmation. |

### 5.3 Statement imports

| ID | Pri | Requirement |
|---|---|---|
| FR-STM-01 | P0 | Accept CSV statements up to a configured size and row limit; reject unsupported types and malformed encodings. |
| FR-STM-02 | P0 | Produce a preview with normalized rows, warnings, and rejected rows before commit. |
| FR-STM-03 | P0 | Commit only validated rows; preview and commit are separate operations. |
| FR-STM-04 | P0 | Detect duplicates within a file and across prior imports using a stable fingerprint. |
| FR-STM-05 | P0 | Keep imported transactions distinct from payment allocations. |
| FR-STM-06 | P0 | Store original uploads privately; parse transiently and retain only what the audit and reconciliation need. |
| FR-STM-07 | P0 | Record import metadata: source filename, checksum, row counts, status, actor, timestamps. |

### 5.4 Reconciliation

| ID | Pri | Requirement |
|---|---|---|
| FR-REC-01 | P0 | Generate candidates deterministically from exact reference, amount, date window, and normalized payer similarity. |
| FR-REC-02 | P0 | Use a transparent, versioned scoring function; store per-signal evidence. |
| FR-REC-03 | P0 | Preserve multiple candidates when ambiguity remains. |
| FR-REC-04 | P0 | Support statuses `unmatched`, `candidate_found`, `needs_review`, `confirmed`, `rejected`, `duplicate_or_already_allocated`. |
| FR-REC-05 | P0 | A suggestion never changes payment or obligation status. |
| FR-REC-06 | P0 | Only an authorized human can confirm or reject; the actor and timestamp are stored. |
| FR-REC-07 | P0 | Confirmation is atomic and idempotent; a transaction is allocated at most once. |
| FR-REC-08 | P0 | Confirmation creates exactly one allocation and one audit event in one transaction. |
| FR-REC-09 | P0 | In the MVP, one transaction allocates in full to one obligation; partial fee payment comes from a smaller transaction. Reject over-allocation and preserve the remaining balance. Splitting one transaction across obligations is out of scope without a schema ADR. |
| FR-REC-10 | P1 | AI may explain candidate evidence but cannot confirm, reject, or write financial state. |

### 5.5 Manual payments

| ID | Pri | Requirement |
|---|---|---|
| FR-PAY-01 | P0 | Allow an authorized user to record an observed payment with origin `manual`, amount, date, and target obligation; it produces the same allocation, audit, and outbox semantics as a confirmed statement match. |
| FR-PAY-02 | P0 | Distinguish manual records from imported statement evidence in lists, receipts, and reports; never label a manual record as bank-verified. |
| FR-PAY-03 | P0 | Require human entry and confirmation; no manual payment is inferred from AI output or free text without explicit review. |

### 5.6 Receipts, reminders, reports, audit

| ID | Pri | Requirement |
|---|---|---|
| FR-RCP-01 | P0 | Issue a receipt only for a confirmed allocation. |
| FR-RCP-02 | P0 | Receipt numbers are unique per workspace and derived from persisted state. |
| FR-REM-01 | P0 | Compose a reminder preview from approved fields for an outstanding obligation. |
| FR-REM-02 | P0 | Generate a prefilled `wa.me` link; never auto-send. |
| FR-REM-03 | P0 | Track reminder state as `drafted`, `link_opened`, or `marked_sent_by_user`; never claim provider delivery without a confirmed provider. |
| FR-REM-04 | P1 | AI drafts reminder text from approved facts; tutor edits and approves. |
| FR-RPT-01 | P0 | Show daily operational totals: expected, confirmed, outstanding, overdue, unmatched. |
| FR-RPT-02 | P0 | Show per-student outstanding and confirmed payment history. |
| FR-RPT-03 | P1 | Export ledger and report data as CSV with formula-injection protection. |
| FR-RPT-04 | P1 | Charts for collection trend and outstanding aging using Recharts. |
| FR-AUD-01 | P0 | Append audit records for financial mutations with actor, action, entity, before/after state, and timestamp. |
| FR-AUD-02 | P0 | Display a filterable audit trail for a workspace. |
| FR-AUD-03 | P1 | Chain audit records with a versioned hash checkpoint. |

### 5.7 AI

| ID | Pri | Requirement |
|---|---|---|
| AI-01 | P1 | Use a server-only OpenAI-compatible DeepSeek client; the key never reaches the browser. |
| AI-02 | P1 | Require strict JSON schema validation for every model response; reject malformed output safely. |
| AI-03 | P1 | Send minimum necessary, redacted context; no phone numbers, full statements, or unnecessary PII. |
| AI-04 | P1 | Agent failure or provider outage must not block manual ledger and reconciliation workflows. |
| AI-05 | P1 | No agent tool may directly mutate financial state or execute SQL/code. |
| AI-06 | P1 | Record redacted agent-run metadata: agent, version, task, model, tokens, latency, status, hashes. |
| AI-07 | P1 | Maintain an evaluation dataset and regression tests for structured outputs. |

## 6. UX requirements

**Phase 3 implementation:** The responsive authenticated shell, desktop/mobile navigation, design-system components, sign-in, workspace selection/creation, role-aware settings/member management, and backend-pending product screens are implemented. Financial screens contain no fabricated data. Demo entry remains unavailable pending the backend boundary.

### Screens

1. **Landing / demo entry** — clear product statement, demo entry, sign-in.
2. **Overview** — expected, confirmed, outstanding, overdue, unmatched; next actions.
3. **Students** — searchable list; profile; fee structure; obligations.
4. **Fee Ledger** — obligations by period, status, and student; create/waive actions.
5. **Reconciliation** — unmatched queue, candidates with evidence, confirm/reject.
6. **Reminders** — outstanding list, editable draft, open WhatsApp, record outcome.
7. **Reports** — collection and aging summaries, export.
8. **Settings** — workspace profile, members, data/retention, demo reset.

### Design system

- Background `#FAFAF5`; surfaces white; accent `#2E7D32`; text `#333333`.
- Neutral borders, radii 6–10px, restrained shadows.
- Tabular numerals for money; INR formatting with grouping; paise shown where meaningful.
- Status colors are semantic and never the only signal (text label always present).
- Native accessible controls; labeled inputs; visible focus; keyboard-operable dialogs and menus.
- Empty, loading, error, and success states for every data view.
- Responsive at 360px, 390px, and desktop. Desktop navigation: Overview, Students, Fee Ledger, Reconciliation, Reminders, Reports, Settings. Mobile navigation: Overview, Students, Reconcile, More.

### Money presentation

Authoritative values are integer paise. Display formatting is a boundary concern. Rounding must never occur in storage or arithmetic; any presentational rounding is explicit and tested.

## 7. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | API p95 under 400ms for ledger reads on the demo dataset, excluding cold start. |
| NFR-02 | Initial authenticated dashboard interactive under 3s on a mid-range mobile connection. |
| NFR-03 | Health endpoints distinguish liveness from readiness (database reachable). |
| NFR-04 | Errors return a consistent envelope with a request ID and no sensitive payloads. |
| NFR-05 | All timestamps stored in UTC (`timestamptz`); presentation uses workspace timezone. |
| NFR-06 | No secret in frontend bundles, logs, error messages, or commits. |
| NFR-07 | Deterministic tests; no test depends on a live AI or messaging provider. |
| NFR-08 | Migrations apply cleanly to an empty database and are reversible where practical. |
| NFR-09 | Public demo remains available when homelab services are offline. |
| NFR-10 | Accessibility: keyboard-operable primary flows, labeled controls, visible focus, adequate contrast. |

## 8. Out of scope for the MVP

- Payment gateways, fund movement, escrow, or collections.
- Automatic statement retrieval from banks or UPI apps.
- Screenshot/OCR payment verification.
- WhatsApp Business API delivery, read receipts, or delivery claims.
- Multi-currency, GST filing, formal accounting exports for auditors.
- Attendance, exams, homework, timetable, or parent chat.
- Native mobile applications.
- WebSockets or real-time multi-user editing.
- Microservices, Kubernetes, Kafka, Valkey/Redis, vector databases, embeddings.
- PQC audit checkpoints (portfolio experiment, Phase 10).

## 9. Success metrics

Product and build quality are measured by verifiable behavior, not vanity metrics.

- A new evaluator completes import → reconcile → confirm → receipt in under two minutes using synthetic data.
- Zero unauthorized cross-workspace access in the isolation test suite.
- Zero duplicate allocations under repeated confirmation and re-import tests.
- 100% of financial mutation tests assert an audit record.
- Demo works without any homelab dependency.
- Documented limitations match the observed implementation.

## 10. Assumptions and open questions

1. Tutors experience statement-to-fee reconciliation as a recurring pain; validate with 3–5 tutors before advanced infrastructure.
2. The first target user is an independent tutor rather than a coaching centre; confirm during validation.
3. Supabase's supported PostgreSQL version and connection pooling fit the deployment plan; confirm when provisioned.
4. Railway can host the FastAPI API and worker within the selected plan; confirm before Phase 9.
5. Partial payments are represented by transactions smaller than the obligation; one transaction is allocated in full to one obligation in the MVP. Splitting a single transaction across obligations is deferred and requires a schema ADR.
6. CSV formats vary by bank; the initial parser supports a documented generic column set plus a configurable mapping, not every bank format.
7. Whether an Audit hash chain is P0 or P1; currently planned P1 but the append-only audit itself is P0.

These are assumptions, not verified facts. Do not present them as validated in product copy.
