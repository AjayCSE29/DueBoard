from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.db import models as _models  # noqa: F401
from app.db.base import Base

config = context.config
target_metadata = Base.metadata


def _migration_url() -> str:
    settings = get_settings()
    if not settings.migration_database_url:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL is required for Alembic. "
            "Use the migration role, not the runtime application role."
        )
    return settings.migration_database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_migration_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(_migration_url(), poolclass=pool.NullPool)
    try:
        with connectable.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
