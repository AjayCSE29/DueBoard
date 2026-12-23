from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin

if TYPE_CHECKING:
    from app.domain.fees.models import FeeObligation
    from app.domain.imports.models import ImportedTransaction


class ReconciliationCandidate(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "reconciliation_candidates"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_reconciliation_candidates_workspace_id_id"),
        UniqueConstraint(
            "workspace_id",
            "transaction_id",
            "obligation_id",
            "score_version",
            name="uq_reconciliation_candidates_workspace_txn_obligation_version",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "transaction_id"],
            ["imported_transactions.workspace_id", "imported_transactions.id"],
            name="fk_reconciliation_candidates_workspace_transaction",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "obligation_id"],
            ["fee_obligations.workspace_id", "fee_obligations.id"],
            name="fk_reconciliation_candidates_workspace_obligation",
            ondelete="CASCADE",
        ),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint("score_version <> ''", name="score_version_required"),
        CheckConstraint(
            "status IN ('suggested', 'needs_review', 'confirmed', 'rejected', 'superseded')",
            name="status_allowed",
        ),
        Index(
            "ix_reconciliation_candidates_workspace_status_score", "workspace_id", "status", "score"
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    obligation_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    score_version: Mapped[str] = mapped_column(Text, nullable=False)
    signals: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="suggested")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    transaction: Mapped[ImportedTransaction] = relationship(
        back_populates="candidates",
        foreign_keys=(
            "[ReconciliationCandidate.workspace_id, ReconciliationCandidate.transaction_id]"
        ),
        overlaps="obligation",
    )
    obligation: Mapped[FeeObligation] = relationship(
        foreign_keys=(
            "[ReconciliationCandidate.workspace_id, ReconciliationCandidate.obligation_id]"
        ),
        overlaps="candidates,transaction",
    )
