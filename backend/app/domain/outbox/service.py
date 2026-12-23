from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.safety import assert_safe_payload
from app.domain.audit.service import WorkspaceContextError
from app.domain.outbox.models import OutboxEvent


def enqueue_outbox_event(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
) -> OutboxEvent:
    """Insert an outbox event atomically in the caller's transaction.

    This phase does not publish or process outbox events.
    """
    context_workspace = session.scalar(text("SELECT app.current_workspace_id()"))
    if not isinstance(context_workspace, uuid.UUID):
        raise WorkspaceContextError("Workspace context is required for outbox events.")
    if context_workspace != workspace_id:
        raise WorkspaceContextError("Workspace context does not match the outbox workspace.")
    if not aggregate_type or not event_type:
        raise ValueError("aggregate_type and event_type are required.")

    assert_safe_payload(payload, label="outbox payload")
    event = OutboxEvent(
        workspace_id=workspace_id,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        event_type=event_type,
        payload=payload,
        attempts=0,
    )
    session.add(event)
    session.flush()
    return event
