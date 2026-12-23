from __future__ import annotations

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin

if TYPE_CHECKING:
    from app.domain.students.models import Student


class FeeStructure(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "fee_structures"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_fee_structures_workspace_id_id"),
        ForeignKeyConstraint(
            ["workspace_id", "student_id"],
            ["students.workspace_id", "students.id"],
            name="fk_fee_structures_workspace_student",
            ondelete="CASCADE",
        ),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint("cadence IN ('monthly', 'quarterly', 'custom')", name="cadence_allowed"),
        CheckConstraint("due_day BETWEEN 1 AND 28", name="due_day_range"),
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="end_date_not_before_start",
        ),
        Index(
            "ix_fee_structures_workspace_student_active", "workspace_id", "student_id", "is_active"
        ),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cadence: Mapped[str] = mapped_column(Text, nullable=False, default="monthly")
    due_day: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)

    student: Mapped[Student] = relationship(
        back_populates="fee_structures",
        foreign_keys="[FeeStructure.workspace_id, FeeStructure.student_id]",
        overlaps="obligations",
    )
    obligations: Mapped[list[FeeObligation]] = relationship(
        back_populates="fee_structure",
        foreign_keys="[FeeObligation.workspace_id, FeeObligation.fee_structure_id]",
        overlaps="student",
        passive_deletes=True,
    )


class FeeObligation(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "fee_obligations"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_fee_obligations_workspace_id_id"),
        ForeignKeyConstraint(
            ["workspace_id", "student_id"],
            ["students.workspace_id", "students.id"],
            name="fk_fee_obligations_workspace_student",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "fee_structure_id"],
            ["fee_structures.workspace_id", "fee_structures.id"],
            name="fk_fee_obligations_workspace_structure",
            ondelete="CASCADE",
        ),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint(
            "lifecycle_status IN ('active', 'waived', 'cancelled')",
            name="lifecycle_status_allowed",
        ),
        CheckConstraint(
            "lifecycle_status <> 'waived' OR waived_reason IS NOT NULL",
            name="waived_reason_required",
        ),
        CheckConstraint(
            "lifecycle_status = 'waived' OR waived_reason IS NULL",
            name="waived_reason_only_when_waived",
        ),
        Index(
            "ix_fee_obligations_workspace_lifecycle_due",
            "workspace_id",
            "lifecycle_status",
            "due_date",
        ),
        Index("ix_fee_obligations_workspace_student_due", "workspace_id", "student_id", "due_date"),
        Index(
            "uq_fee_obligations_adhoc_period",
            "workspace_id",
            "student_id",
            "period_start",
            "period_end",
            unique=True,
            postgresql_where=text("fee_structure_id IS NULL"),
        ),
        Index(
            "uq_fee_obligations_structure_period",
            "workspace_id",
            "student_id",
            "fee_structure_id",
            "period_start",
            "period_end",
            unique=True,
            postgresql_where=text("fee_structure_id IS NOT NULL"),
        ),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    fee_structure_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=True
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    waived_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    student: Mapped[Student] = relationship(
        back_populates="fee_obligations",
        foreign_keys="[FeeObligation.workspace_id, FeeObligation.student_id]",
        overlaps="fee_structure,obligations",
    )
    fee_structure: Mapped[FeeStructure | None] = relationship(
        back_populates="obligations",
        foreign_keys="[FeeObligation.workspace_id, FeeObligation.fee_structure_id]",
        overlaps="student",
    )
