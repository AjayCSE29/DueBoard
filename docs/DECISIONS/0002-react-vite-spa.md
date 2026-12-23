# ADR 0002 — React 19 + Vite SPA instead of Next.js

- **Status:** Accepted
- **Date:** 2026-12-23
- **Supersedes:** Earlier product blueprint assumption of Next.js 16
- **Related:** ADR 0008

## Context

An earlier DueBoard blueprint assumed Next.js. The master engineering directive for this build specifies React 19 with Vite, strict TypeScript, Tailwind CSS 4 via the official Vite integration, Recharts, and Lucide React. DueBoard is an authenticated operational tool; its SEO needs are limited to the public landing page. The API is a separate FastAPI service, so Next.js server routes would duplicate backend responsibility.

## Decision

Use a **React 19 single-page application built with Vite**, deployed as static assets on Vercel with an SPA rewrite. Routing uses React Router; server state uses TanStack Query; forms use React Hook Form with Zod on the client, while the backend remains authoritative. Supabase JS is used only for authentication and session retrieval.

## Consequences

### Positive

- Simple static deployment and clear separation from the FastAPI backend.
- Fast local feedback and a small runtime surface.
- No duplicate server logic or accidental trust in frontend validation.
- Matches the mandated stack and the design system requirements.

### Negative

- No server-side rendering for the authenticated app; acceptable for an operational tool.
- Public landing-page SEO is limited to static metadata and prerender options.
- Bundle size and code splitting require attention.

### Mitigations

- Route-level code splitting and a lean dependency set.
- Static meta tags for the public entry; reconsider prerendering only if SEO becomes a measured need.
- Accessibility and responsive testing at 360px/390px in a real browser.

## Alternatives considered

- **Next.js:** rejected for this build because the directive specifies Vite and the backend is FastAPI.
- **Remix:** unnecessary server coupling for the same reason.
- **Plain React without a router:** insufficient for the multi-screen navigation model.

## Follow-ups

- Record the router/query/form library choices in Phase 1 if they change.
- Do not add a second validation source of truth; share schemas where practical and keep server validation authoritative.
