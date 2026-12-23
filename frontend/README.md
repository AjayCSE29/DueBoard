# DueBoard frontend

React 19 + Vite + strict TypeScript foundation for DueBoard. Phase 1 contains a minimal boot screen and the tested money-formatting boundary; product screens are not implemented yet.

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
```

## Money formatting

`src/lib/money.ts` accepts **integer paise** as a non-negative safe integer and returns an INR display string using BigInt integer division and `Intl.NumberFormat('en-IN')`. It rejects floats, negatives, non-finite values, and values outside the safe integer range. Authoritative financial arithmetic remains on the integer-paise server boundary; this utility only formats display values.

Tests in `src/lib/money.test.ts` cover zero, one paise, whole rupees, values with paise, Indian grouping, the maximum safe value, and invalid input.

## Structure

- `src/App.tsx` — Phase 1 boot screen (no business workflows).
- `src/lib/money.ts` — display formatting contract.
- `src/index.css` — Tailwind entry and base tokens.

Routing, data fetching, design-system components, and product screens arrive in Phase 3.
