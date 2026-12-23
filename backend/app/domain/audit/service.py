from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.safety import assert_safe_payload
from app.domain.audit.models import AuditEvent
from app.domain.enums import ActorType


class WorkspaceContextError(RuntimeError):
    """The database transaction is missing the required workspace context."""


def _current_workspace_id(session: Session) -> uuid.UUID | None:
    value = session.scalar(text("SELECT app.current_workspace_id()"))
    return value if isinstance(value, uuid.UUID) else None


def _current_user_id(session: Session) -> uuid.UUID | None:
    value = session.scalar(text("SELECT app.current_user_id()"))
    return value if isinstance(value, uuid.UUID) else None


def record_audit_event(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    actor_type: ActorType,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    before_state: dict[str, Any] | None = None,
    after_state: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> AuditEvent:
    """Append an audit event inside the caller's transaction.

    A successful call requires the transaction-local workspace context, so it
    cannot write into a workspace the caller is not currently scoped to.
    """
    context_workspace = _current_workspace_id(session)
    if context_workspace is None:
        raise WorkspaceContextError("Workspace context is required for audit events.")
    if context_workspace != workspace_id:
        raise WorkspaceContextError("Workspace context does not match the audit workspace.")

    parsed_actor = ActorType(actor_type)
    if parsed_actor is ActorType.USER:
        if actor_user_id is None or actor_user_id != _current_user_id(session):
            raise WorkspaceContextError("User audit actor must match the current user.")
    elif actor_user_id is not None:
        raise WorkspaceContextError("System and worker audit actors must not carry a user id.")

    for label, payload in (
        ("before_state", before_state),
        ("after_state", after_state),
        ("metadata", metadata),
    ):
        if payload is not None:
            assert_safe_payload(payload, label=label)

    # Serialize sequence allocation per workspace without a table-wide lock.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:workspace_id, 0))"),
        {"workspace_id": str(workspace_id)},
    )
    last_sequence = session.scalar(
        select(func.coalesce(func.max(AuditEvent.sequence), 0)).where(
            AuditEvent.workspace_id == workspace_id
        )
    )
    sequence = int(last_sequence or 0) + 1

    event = AuditEvent(
        workspace_id=workspace_id,
        sequence=sequence,
        actor_user_id=actor_user_id,
        actor_type=parsed_actor.value,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_state=before_state,
        after_state=after_state,
        metadata_json=metadata,
    )
    if created_at is not None:
        if created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware.")
        event.created_at = created_at
    session.add(event)
    session.flush()
    return event
