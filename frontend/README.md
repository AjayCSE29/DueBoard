# DueBoard frontend

React 19 + Vite + strict TypeScript application shell for DueBoard.

## Commands

```bash
npm ci
npm run dev
npm run build
npm run preview
npm run lint
npm run type-check
npm run test
npm run test:watch
npm run format:check
npx playwright install chromium
npm run test:e2e
```

## Architecture

- `src/app/` — providers, router, protected shell, workspace context.
- `src/components/` — design system, navigation, tables, dialogs, states.
- `src/features/` — auth, workspaces, overview, product-screen shells, settings.
- `src/lib/` — env validation, typed API client, permissions, status, money.
- `e2e/` — Playwright browser tests.

Public configuration only:

- `VITE_API_BASE_URL`
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`

Missing configuration shows a configuration-required screen. Never place a service-role, database,
AI provider, or other private key in Vite environment variables.

## Money

`src/lib/money.ts` remains the single monetary display boundary. It accepts non-negative safe-integer
paise, rejects invalid values, and formats with BigInt integer arithmetic and
`Intl.NumberFormat('en-IN')`. Authoritative calculations stay on the integer-paise server boundary.

## Honest limits

- Financial screens are shells until their backend APIs exist; no totals or financial rows are fabricated.
- Public demo entry is unavailable because the backend has no safe demo authorization boundary and hides demo rows from ordinary tenant access.
- Playwright uses a test-only Supabase-compatible session and intercepted identity API because no live Supabase project is configured. That harness is not part of production authentication.

Browser evidence is stored under `../docs/evidence/phase3/`.
