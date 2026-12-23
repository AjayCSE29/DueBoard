# Phase 3C browser evidence

Captured by the Playwright `demo` project against a real local FastAPI backend,
PostgreSQL, migration `0005_demo_session_hardening`, and the demo-only Vite
build without Supabase configuration.

| File | View |
|---|---|
| `desktop-demo-overview.png` | Desktop synthetic demo overview and persistent banner |
| `desktop-demo-students.png` | Desktop demo Students route with banner and pending API state |
| `mobile-demo-overview-390.png` | 390px demo overview after tab reload |
| `mobile-demo-students-360.png` | 360px demo Students route |
| `desktop-demo-verification-unavailable.png` | Transient restore outage with retained token and Retry verification |
| `mobile-demo-expired-390.png` | Invalid/expired stored token cleared with honest sign-in notice |

The demo-only Playwright server is configured with `VITE_DEMO_ENTRY_ENABLED=true`
and no `VITE_SUPABASE_URL`/`VITE_SUPABASE_ANON_KEY`. The backend demo server
uses `DEMO_ENABLED=true`, `DEMO_TOKEN_TTL_SECONDS=1800`, a test-only HMAC secret,
and a test-only trusted proxy CIDR so each browser test can use a distinct
client IP. No production credentials are used, and no API success response is
faked.

The transient-outage browser test simulates only a `503` response for
`GET /api/v1/demo/session`, confirms the same token is retained across repeated
retries, then removes the simulation and restores against the real backend. It
asserts that no new `POST /api/v1/demo/sessions` occurred.
