from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin

if TYPE_CHECKING:
    from app.domain.fees.models import FeeObligation
    from app.domain.students.models import Student


class Reminder(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_reminders_workspace_id_id"),
        ForeignKeyConstraint(
            ["workspace_id", "student_id"],
            ["students.workspace_id", "students.id"],
            name="fk_reminders_workspace_student",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('drafted', 'link_opened', 'marked_sent_by_user', 'cancelled')",
            name="status_allowed",
        ),
        CheckConstraint("channel = 'whatsapp_link'", name="channel_allowed"),
        CheckConstraint("body <> '' AND char_length(body) <= 2000", name="body_length"),
        Index("ix_reminders_workspace_created", "workspace_id", "created_at"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="drafted")
    channel: Mapped[str] = mapped_column(Text, nullable=False, default="whatsapp_link")
    created_by: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    link_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    marked_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)

    student: Mapped[Student] = relationship(
        back_populates="reminders",
        foreign_keys="[Reminder.workspace_id, Reminder.student_id]",
    )
    obligation_links: Mapped[list[ReminderObligation]] = relationship(
        back_populates="reminder",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="[ReminderObligation.workspace_id, ReminderObligation.reminder_id]",
        overlaps="obligation",
    )


class ReminderObligation(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, Base):
    __tablename__ = "reminder_obligations"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "reminder_id",
            "obligation_id",
            name="uq_reminder_obligations_workspace_reminder_obligation",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "reminder_id"],
            ["reminders.workspace_id", "reminders.id"],
            name="fk_reminder_obligations_workspace_reminder",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "obligation_id"],
            ["fee_obligations.workspace_id", "fee_obligations.id"],
            name="fk_reminder_obligations_workspace_obligation",
            ondelete="CASCADE",
        ),
        Index("ix_reminder_obligations_workspace_obligation", "workspace_id", "obligation_id"),
    )

    reminder_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    obligation_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    reminder: Mapped[Reminder] = relationship(
        back_populates="obligation_links",
        foreign_keys="[ReminderObligation.workspace_id, ReminderObligation.reminder_id]",
        overlaps="obligation",
    )
    obligation: Mapped[FeeObligation] = relationship(
        foreign_keys="[ReminderObligation.workspace_id, ReminderObligation.obligation_id]",
        overlaps="obligation_links,reminder",
    )
