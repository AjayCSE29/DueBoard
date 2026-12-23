# ADR 0010 — Python 3.13, uv, Ruff, and strict mypy

- **Status:** Accepted
- **Date:** 2026-12-23
- **Related:** ADR 0001, ADR 0008

## Context

The backend must run on a reproducible Python version even though the development workstation ships a newer system interpreter (3.14). The project needs one formatter/linter, one type checker, a locked dependency graph, and deterministic tests. Multiple tools with overlapping responsibilities would add noise and inconsistent results.

## Decision

- Pin **Python 3.13** with `backend/.python-version` and `requires-python = ">=3.13,<3.14"`. Provision it with `uv`; do not silently use another interpreter.
- Manage dependencies and the virtual environment with **uv** and commit `backend/uv.lock`. CI uses `uv sync --frozen`.
- Format and lint with **Ruff** (`ruff format` and `ruff check`), including import ordering and security-oriented rules for application code.
- Type-check with **mypy strict** for the application package. Migrations are executed as operational code and are excluded from mypy, but remain Ruff-formatted.
- Test with **pytest**; tests are offline and deterministic. A real PostgreSQL integration check is skipped only when `DATABASE_URL` is not configured, and `scripts/check.sh` requires database configuration so the verification path cannot silently skip it.

## Consequences

### Positive

- One exact interpreter and one lockfile produce the same environment locally and in CI.
- Fast formatting/linting and a strict type gate.
- No ambiguity about which type checker is authoritative.

### Negative

- A strict mypy baseline can slow some library-heavy changes.
- Python 3.13 must be downloaded on machines that only have a newer interpreter.
- Ruff and mypy cover different classes of defects; both must run.

### Mitigations

- Keep public functions fully annotated and validate at boundaries with Pydantic.
- Add narrow, documented ignores only if a third-party stub is wrong; never disable strictness globally.
- Run the same commands through `scripts/check.sh` and CI.

## Alternatives considered

- **System Python 3.14:** rejected; the stack and lockfile target 3.13.
- **pip/poetry:** workable, but uv provides fast, reproducible interpreter and dependency management.
- **pyright instead of mypy:** viable, but two type checkers are unnecessary; mypy was chosen for Phase 1 and stays authoritative.
- **Black + Flake8 + isort:** redundant with Ruff.

## Follow-ups

- Revisit the Python pin only with a deliberate stack upgrade and CI evidence.
- Keep dependency additions reviewed and locked.
