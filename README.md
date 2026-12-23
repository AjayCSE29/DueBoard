# DueBoard

DueBoard is a fee-operations and payment-reconciliation workspace for independent tutors and small tuition businesses in India. It answers three operational questions:

1. What fees were due?
2. Which payments are confirmed, and which statement transactions remain unmatched?
3. What should the tutor follow up on next?

DueBoard records obligations, imports bank/UPI statement CSVs, proposes evidence-backed matches, and asks a human to confirm every payment. It does **not** process payments, hold funds, collect banking credentials, or treat an AI suggestion as financial truth.

> **Project status: Phase 0 — planning and documentation.**
> The repository currently contains the engineering plan, specifications, and decision records. Application code, database migrations, and deployments do not exist yet. Each phase is gated by the acceptance criteria in [`docs/ROADMAP.md`](docs/ROADMAP.md); documentation status is updated only when working code is verified.

## Product thesis

> Turn messy student fee records and payment statements into a clear, reviewable fee ledger — with less manual reconciliation and fewer missed follow-ups.

The product wedge is reconciliation: import a messy statement, surface plausible and ambiguous matches with evidence, and keep the tutor in control of every confirmation.

## Planned architecture

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS 4, Recharts, Lucide React.
- **Backend:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Psycopg 3, HTTPX.
- **Database and identity:** Supabase PostgreSQL and Auth, workspace-scoped access, RLS defense in depth, private statement storage.
- **AI:** DeepSeek via the JarvisLabs Token Factory OpenAI-compatible Chat Completions API, behind strict schemas and human approval.
- **Deployment:** Vercel (frontend), Railway (API and worker), Supabase (database, auth, storage), GitHub Actions (CI).
- **Async processing:** PostgreSQL transactional outbox and a worker. No Kafka, Redis/Valkey, microservices, or vector database in the MVP.

The backend is a **modular monolith**. PostgreSQL is the source of truth. Monetary values are integer paise. Every financial mutation produces an audit record. Reconciliation suggestions never confirm themselves.

## Repository layout (target)

```
DueBoard/
  frontend/            React 19 + Vite application
  backend/             FastAPI application, worker, migrations, tests
  docs/                Product, architecture, security, testing, roadmap, ADRs
  infra/               Docker, deployment and later homelab assets
  scripts/             Reproducible developer and CI helpers
  .github/workflows/   Continuous integration and deployment
  AGENTS.md            Permanent engineering instructions
```

Phase 0 creates only `docs/`, `AGENTS.md`, and repository metadata. Phase 1 establishes the application directories.

## Documentation

| Document | Purpose |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Permanent implementation rules for engineers and agents |
| [`docs/PRODUCT_SPEC.md`](docs/PRODUCT_SPEC.md) | Problems, users, journeys, requirements, scope |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System structure, module boundaries, data flows |
| [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) | Entities, relationships, financial invariants |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Threat model and security controls |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Reproducible local environment |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy, invariants, CI gates |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, dependencies, acceptance criteria, status |
| [`docs/DECISIONS/`](docs/DECISIONS/) | Architecture decision records |

## Local development

The reproducible environment is specified in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md). It will be usable after Phase 1. Prerequisites (verified on the current workstation where noted):

- Node.js 20+ (verified: 24.22.3) and npm 10+ (verified: 11.19.1)
- Python 3.13 via `uv` (system Python is 3.14; `uv` will provision 3.13)
- Docker (verified: 29.10.1)
- PostgreSQL 16+ for local tests (verified: 16.15)
- Supabase project for identity/storage integration tests (not provisioned yet)

## Deployment

The MVP deployment target is Vercel + Railway + Supabase. The homelab, K3s, Kafka, Valkey, and observability profile is explicitly deferred to Phase 10 and must not be required for the public demo.

## Secrets

Never commit credentials. `.env` is ignored; [`.env.example`](.env.example) documents required variables with placeholders. DeepSeek and Supabase service-role keys are server-only and must never appear in frontend bundles, logs, commits, or documentation.

## License

No license has been selected yet. Until one is added, the repository is not licensed for redistribution.
