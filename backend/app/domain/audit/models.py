from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, WorkspaceScopedMixin


class AuditEvent(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("workspace_id", "sequence", name="uq_audit_events_workspace_sequence"),
        CheckConstraint("sequence > 0", name="sequence_positive"),
        CheckConstraint("actor_type IN ('user', 'system', 'worker')", name="actor_type_allowed"),
        CheckConstraint(
            "(actor_type = 'user' AND actor_user_id IS NOT NULL) OR actor_type <> 'user'",
            name="user_actor_required",
        ),
        CheckConstraint("action <> '' AND char_length(action) <= 120", name="action_length"),
        CheckConstraint(
            "entity_type <> '' AND char_length(entity_type) <= 80",
            name="entity_type_length",
        ),
        Index("ix_audit_events_workspace_created", "workspace_id", "created_at"),
        Index("ix_audit_events_workspace_entity", "workspace_id", "entity_type", "entity_id"),
    )

    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=True
    )
    actor_type: Mapped[str] = mapped_column(Text, nullable=False, default="user")
    action: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    before_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column("metadata", JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
