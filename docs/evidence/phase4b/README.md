# Phase 4B student management evidence

Captured by the Playwright normal project against the existing test-only
Supabase-compatible session and deterministic same-origin student API fixture.
These tests exercise the real React Students screen, React Query hooks, Zod
contracts and UI interactions; they do not claim a live PostgreSQL run. The real
student backend, authorization and RLS tests remain in the Phase 4A backend suite.

| File | View |
|---|---|
| `desktop-students-created.png` | Desktop Students table after creating a validated student |
| `mobile-students-390.png` | 390px Students screen with no page-level horizontal overflow |

The browser suite covers list/search/no-results, active/archived/all filters,
pagination parameters, create/validation, edit with explicit optional clearing,
profile details, archive confirmation and restore, viewer read-only controls,
owner/admin/tutor controls, workspace switching without stale records, API
failure/retry, and demo mode making zero student API requests. The same routes
are checked at 360px, 390px and desktop widths.
