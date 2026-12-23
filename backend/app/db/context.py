from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.database import Database


def set_user_context(session: Session, user_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('app.current_user_id', :user_id, true)"),
        {"user_id": str(user_id)},
    )


def set_workspace_context(session: Session, workspace_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('app.current_workspace_id', :workspace_id, true)"),
        {"workspace_id": str(workspace_id)},
    )


@contextmanager
def user_transaction(database: Database, user_id: uuid.UUID) -> Iterator[Session]:
    """Open a transaction with transaction-local authenticated-user context."""
    with database.session() as session, session.begin():
        set_user_context(session, user_id)
        yield session


@contextmanager
def workspace_transaction(
    database: Database,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> Iterator[Session]:
    """Open a transaction with transaction-local user and workspace context."""
    with database.session() as session, session.begin():
        set_user_context(session, user_id)
        set_workspace_context(session, workspace_id)
        yield session
