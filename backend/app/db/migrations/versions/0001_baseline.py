"""Create the empty Phase 1 baseline.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-23 00:00:00+00:00

No business tables are created in Phase 1. This revision establishes the
migration chain and proves that Alembic can upgrade and downgrade a clean
database. Phase 2 adds the workspace-scoped schema.
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
