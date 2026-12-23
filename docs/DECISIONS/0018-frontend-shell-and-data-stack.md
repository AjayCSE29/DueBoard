# ADR 0018 — Frontend shell, authentication, and typed data stack

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0002, ADR 0011, ADR 0015, ADR 0017

## Context

Phase 1 deferred routing, server state, authentication, and forms until the API and role model existed. Phase 3 now needs a responsive application shell, real Supabase sign-in, typed identity/workspace data, workspace creation and selection, role-aware member management, and honest states for product APIs that do not exist yet. The frontend must not become a second source of authorization or fabricate financial data.

## Decision

- **Routing:** React Router 7 with explicit routes for `/overview`, `/students`, `/fee-ledger`, `/reconciliation`, `/reminders`, `/reports`, and `/settings`; `/sign-in` public; `/` redirects to overview after authentication; unknown paths render a not-found screen.
- **Server state:** TanStack Query 5 with a centralized query client. Queries use typed Zod schemas; API errors suppress retries for 401/403/404/422 and retry transient failures at most once.
- **Authentication:** Supabase JS with email/password sign-in and session persistence. `AuthProvider` exposes only session/user state, sign-in/sign-out, and an access-token provider. API requests retrieve the current Supabase token and send it as a Bearer token.
- **API client:** one typed client with:
  - Zod response validation;
  - normalized `ApiError` envelope handling for 401/403/404/422/503, malformed responses, network failures, and timeouts;
  - safe user-facing messages;
  - session-expired handling that signs out instead of retrying.
- **Forms:** React Hook Form + Zod for sign-in, workspace creation, and member addition; backend validation remains authoritative.
- **Workspace context:** selected workspace ID is a convenience stored in `localStorage`, always validated against the real `/me/workspaces` response; the role always comes from the backend workspace record, never a URL/body field.
- **Role UI:** capability checks mirror the Phase 2 corrected matrix. Owners manage workspace and membership; admins read member/audit data but cannot manage; tutors cannot view members; viewers are read-only. Backend authorization remains authoritative.
- **Navigation:** exact desktop destinations plus four mobile bottom destinations (Overview, Students, Reconcile, More). More opens an accessible dialog containing Fee Ledger, Reminders, Reports, Settings, account, and sign-out.
- **Design system:** shared buttons, inputs, selects, labels, fields, tables, badges, dialogs, skeletons, empty/error/pending states, workspace selector, page headers, and toast notifications. Owner/admin membership management uses the real identity APIs; the add-member form explicitly states that the backend accepts an existing user UUID and does not send invitations.
- **Honest pending states:** financial screens render backend-pending states rather than fake totals. The Overview shows only live workspace identity data.
- **Demo boundary:** the backend seed hides demo workspaces from ordinary app-role access and provides no safe public demo authorization API. The frontend therefore shows an explicit demo-unavailable notice and does **not** bypass RLS, seed a fake session, or expose demo rows. Demo entry remains incomplete until the backend provides an explicit demo boundary.
- **Verification:** Vitest/Testing Library for components, API/auth/permissions, states, and routing; Playwright for real browser checks at 360, 390, and desktop. Browser tests use a test-only seeded Supabase-compatible session and intercepted same-origin API because no live Supabase project exists; this is not a production bypass.

## Consequences

### Positive

- One authenticated shell and one typed API path for all future product screens.
- No duplicate money formatter or client-side financial authority.
- Role visibility matches API/RLS capabilities.
- Backend-pending screens are clearly nonfunctional rather than misleading.
- Browser checks cover actual layout, navigation, role visibility, workspace creation/selection, keyboard basics, and overflow.

### Negative

- Frontend bundle includes Supabase, router, query, forms, and icons; the current production build warns about a chunk over 500 kB.
- Browser tests depend on Playwright Chromium installation and a test harness because no live Supabase project is configured.
- No public demo can be delivered until a backend demo boundary exists.
- Workspace settings editing is not connected because no update API exists.

### Mitigations

- Typed schemas, tests, and centralized error handling reduce client risk.
- Browser tests run in CI and Check script; screenshots are stored under `docs/evidence/phase3/`.
- Demo limitation is documented on the sign-in screen and in the roadmap.
- Financial screens never display fabricated values.

## Alternatives considered

- **Client-only auth state / bypass:** rejected; violates server authority.
- **Expose the seeded demo workspace to the app role:** rejected; bypasses tenant isolation.
- **Fake financial dashboard:** rejected; violates product truth.
- **Add a second money formatter:** rejected; existing paise boundary is authoritative.
- **Use a heavy component framework:** rejected; native controls plus a small shared system are sufficient.

## Follow-ups

- Add lazy route chunks if bundle size becomes a measured performance problem.
- Implement a safe backend demo authorization boundary before enabling demo entry.
- Add workspace-settings update API before showing edit controls.
- Add live Supabase browser verification when project credentials are available.
