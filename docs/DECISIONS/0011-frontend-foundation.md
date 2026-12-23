# ADR 0011 — Frontend foundation: React 19 + Vite with deferred routing

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0002, ADR 0003

## Context

Phase 1 needs a minimal, buildable frontend foundation and a tested money-formatting boundary. Product navigation, dashboards, and data fetching belong to later phases. Adding a router or server-state library now would create unused structure and premature decisions before the API surface exists.

## Decision

- Use **React 19 with Vite**, strict TypeScript (`strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`), and Tailwind CSS 4 through `@tailwindcss/vite`.
- Lint with ESLint flat config plus typescript-eslint; format with Prettier; test with Vitest.
- Install Recharts and Lucide React as the mandated chart/icon libraries, but do not build product screens in Phase 1.
- Defer React Router and TanStack Query until Phase 3, when route and API needs are concrete.
- Centralize display formatting in `src/lib/money.ts`. It accepts only non-negative safe-integer paise, rejects invalid input, and formats with BigInt integer division plus `Intl.NumberFormat('en-IN')`. It never creates floating-point rupees for authoritative calculations.

## Consequences

### Positive

- The frontend builds, lints, type-checks, and tests with no fake business UI.
- Money formatting is independent of React and covered at boundaries.
- Router/state choices can be made against real Phase 2/3 endpoints.

### Negative

- Phase 3 must add routing and data-fetching foundations, plus their tests.
- The initial app is intentionally a boot screen, not a product experience.
- `Intl` behavior varies by runtime locale data; tests pin the `en-IN` formatter used by the app.

### Mitigations

- Keep the app entry minimal and replace the boot screen in Phase 3.
- Test zero, one paise, whole rupees, paise values, Indian grouping, large safe values, and invalid input.
- Never accept a float or rupee string at the formatting boundary.

## Alternatives considered

- **Add React Router/TanStack Query now:** rejected; unused infrastructure before endpoints exist.
- **Client-side currency formatting with `paise / 100`:** rejected; introduces floating-point display conversion and drift.
- **Server-rendered frontend:** rejected in ADR 0002.

## Follow-ups

- Phase 3 records the router/server-state decision with concrete requirements.
- Share validation schemas with the API only where practical; the backend remains authoritative.
