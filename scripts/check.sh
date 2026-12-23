#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v uv >/dev/null 2>&1; then
  echo "ERROR: uv is required (https://docs.astral.sh/uv/)." >&2
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: npm is required (Node 20+)." >&2
  exit 1
fi

echo "==> Backend: install (Python 3.13, frozen lockfile)"
cd "$ROOT_DIR/backend"
uv sync --frozen --python 3.13

echo "==> Backend: verify database configuration"
uv run python - <<'PY'
from app.core.config import get_settings

settings = get_settings()
if (
    not settings.migration_database_url
    or not settings.database_url
    or not settings.demo_cleanup_database_url
):
    raise SystemExit(
        "ERROR: DATABASE_URL, MIGRATION_DATABASE_URL, and DEMO_CLEANUP_DATABASE_URL "
        "must be configured. Start PostgreSQL (docker compose up -d postgres or "
        "equivalent) and set them in .env."
    )
PY

echo "==> Backend: Alembic upgrade"
uv run alembic upgrade head
uv run alembic check
uv run alembic current

echo "==> Backend: Ruff format check"
uv run ruff format --check .

echo "==> Backend: Ruff lint"
uv run ruff check .

echo "==> Backend: mypy strict"
uv run mypy app

echo "==> Backend: pytest"
uv run pytest -q

echo "==> Frontend: install (clean, lockfile)"
cd "$ROOT_DIR/frontend"
npm ci

echo "==> Frontend: Prettier check"
npm run format:check

echo "==> Frontend: ESLint"
npm run lint

echo "==> Frontend: TypeScript"
npm run type-check

echo "==> Frontend: Vitest"
npm run test

echo "==> Frontend: production build"
npm run build

echo "==> Frontend: browser tests"
# Playwright starts a real demo backend, so pass the configured database URLs
# through to its web-server environment. Production secrets are not involved.
export DATABASE_URL="$(cd "$ROOT_DIR/backend" && uv run python -c 'from app.core.config import get_settings; print(get_settings().database_url or "")')"
export MIGRATION_DATABASE_URL="$(cd "$ROOT_DIR/backend" && uv run python -c 'from app.core.config import get_settings; print(get_settings().migration_database_url or "")')"
export DEMO_CLEANUP_DATABASE_URL="$(cd "$ROOT_DIR/backend" && uv run python -c 'from app.core.config import get_settings; print(get_settings().demo_cleanup_database_url or "")')"
if ! npx playwright --version >/dev/null 2>&1; then
  echo "ERROR: Playwright is not installed in the frontend workspace." >&2
  exit 1
fi
npx playwright install chromium >/dev/null
npm run test:e2e

echo
echo "All checks passed."
