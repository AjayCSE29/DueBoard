# ADR 0006 — AI as a bounded, server-only assistant

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0007

## Context

AI can reduce friction in interpreting messy records, explaining reconciliation evidence, summarizing a ledger, and drafting reminders. It can also hallucinate, leak data, follow prompt injection, or create false financial confidence. The product must work without AI, and financial truth must remain deterministic and human-confirmed.

## Decision

Use the DeepSeek model through the JarvisLabs Token Factory OpenAI-compatible Chat Completions API as a **server-only assistant** behind an interface:

- One provider adapter with timeout, bounded retries, and typed errors.
- Strict Pydantic/JSON schema validation for every response.
- Agents limited to Intake, Reconciliation Assistant, Analysis, and Communication, with a deterministic Orchestrator.
- Read-only, typed tools only. No SQL, code execution, filesystem, arbitrary HTTP, or financial writes.
- Minimum necessary context; redact phone numbers and unnecessary PII; never send full statements.
- Treat imported text as untrusted data and delimit it clearly in prompts.
- Human approval before any consequential proposal is persisted.
- AI failure must not block manual workflows.
- Record only redacted `agent_runs` metadata and hashes, never prompts or raw outputs with PII.
- No embeddings or vector database in the MVP; use SQL and deterministic retrieval.

The verified model identifier is `deepseek-v4.1-flash-1214` at `https://models.jarvislabs.net/v1`. Model availability and JSON-mode behavior were verified in Phase 0 without recording the key.

## Consequences

### Positive

- AI improves interpretation without becoming financial authority.
- Strict schemas and redaction reduce data exposure and unsafe output.
- Deterministic workflows remain the fallback and the source of truth.
- No vector infrastructure to operate.

### Negative

- Provider latency, cost, and availability affect only AI features, not the ledger.
- Prompt maintenance and evaluation are ongoing work.
- Some messy-input cases remain manual when the model output fails validation.

### Mitigations

- Schema validation and safe rejection.
- A regression evaluation dataset with mocked responses in CI.
- Clear UI labels for AI-generated text and explicit review steps.
- Server-side secret storage and log redaction.

## Alternatives considered

- **Autonomous multi-agent framework:** rejected; unnecessary complexity and unsafe write authority.
- **Embeddings/RAG:** rejected for MVP; small structured context is sufficient.
- **Client-side provider calls:** rejected; would expose the key and bypass validation.
- **AI-assisted auto-confirmation:** rejected as a violation of financial truth and human authority.

## Follow-ups

- Phase 6 implements the adapter, agents, evaluations, and redaction tests.
- Revisit model choice only with an evaluation comparison, not for novelty.
