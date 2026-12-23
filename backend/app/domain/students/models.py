from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin

if TYPE_CHECKING:
    from app.domain.fees.models import FeeObligation, FeeStructure
    from app.domain.notifications.models import Reminder


class Student(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_students_workspace_id_id"),
        CheckConstraint("char_length(display_name) BETWEEN 1 AND 120", name="display_name_length"),
        CheckConstraint("status IN ('active', 'archived')", name="status_allowed"),
        CheckConstraint(
            "(status = 'archived') = (archived_at IS NOT NULL)",
            name="archived_at_matches_status",
        ),
        CheckConstraint(
            "contact_phone IS NULL OR char_length(contact_phone) BETWEEN 3 AND 32",
            name="contact_phone_length",
        ),
        CheckConstraint(
            "contact_email IS NULL OR char_length(contact_email) BETWEEN 3 AND 254",
            name="contact_email_length",
        ),
        CheckConstraint("notes IS NULL OR char_length(notes) <= 4000", name="notes_length"),
        Index("ix_students_workspace_status_name", "workspace_id", "status", "display_name"),
    )

    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    contact_phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    guardian_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    fee_structures: Mapped[list[FeeStructure]] = relationship(
        back_populates="student",
        foreign_keys="[FeeStructure.workspace_id, FeeStructure.student_id]",
        passive_deletes=True,
    )
    fee_obligations: Mapped[list[FeeObligation]] = relationship(
        back_populates="student",
        foreign_keys="[FeeObligation.workspace_id, FeeObligation.student_id]",
        overlaps="fee_structure,obligations",
        passive_deletes=True,
    )
    reminders: Mapped[list[Reminder]] = relationship(
        back_populates="student",
        foreign_keys="[Reminder.workspace_id, Reminder.student_id]",
        passive_deletes=True,
    )
