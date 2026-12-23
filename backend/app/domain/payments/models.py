from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin

if TYPE_CHECKING:
    from app.domain.fees.models import FeeObligation
    from app.domain.imports.models import ImportedTransaction


class PaymentAllocation(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_payment_allocations_workspace_id_id"),
        UniqueConstraint("transaction_id", name="uq_payment_allocations_transaction"),
        ForeignKeyConstraint(
            ["workspace_id", "transaction_id"],
            ["imported_transactions.workspace_id", "imported_transactions.id"],
            name="fk_payment_allocations_workspace_transaction",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "obligation_id"],
            ["fee_obligations.workspace_id", "fee_obligations.id"],
            name="fk_payment_allocations_workspace_obligation",
            ondelete="RESTRICT",
        ),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint("status IN ('posted', 'reversed')", name="status_allowed"),
        CheckConstraint(
            "status = 'posted' OR (reversed_at IS NOT NULL AND reversed_by IS NOT NULL)",
            name="reversal_fields_required",
        ),
        CheckConstraint(
            "idempotency_key IS NULL OR char_length(idempotency_key) BETWEEN 8 AND 128",
            name="idempotency_key_length",
        ),
        Index(
            "ix_payment_allocations_workspace_obligation_status",
            "workspace_id",
            "obligation_id",
            "status",
        ),
        Index("ix_payment_allocations_workspace_confirmed_at", "workspace_id", "confirmed_at"),
        Index(
            "uq_payment_allocations_workspace_idempotency",
            "workspace_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    obligation_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confirmed_by: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="posted")
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(Text, nullable=True)

    transaction: Mapped[ImportedTransaction] = relationship(
        foreign_keys="[PaymentAllocation.workspace_id, PaymentAllocation.transaction_id]",
        overlaps="obligation",
    )
    obligation: Mapped[FeeObligation] = relationship(
        foreign_keys="[PaymentAllocation.workspace_id, PaymentAllocation.obligation_id]",
        overlaps="transaction",
    )
    receipt: Mapped[Receipt | None] = relationship(
        back_populates="allocation",
        foreign_keys="[Receipt.workspace_id, Receipt.allocation_id]",
    )


class Receipt(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "receipts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_receipts_workspace_id_id"),
        UniqueConstraint("allocation_id", name="uq_receipts_allocation"),
        UniqueConstraint("workspace_id", "receipt_number", name="uq_receipts_workspace_number"),
        ForeignKeyConstraint(
            ["workspace_id", "allocation_id"],
            ["payment_allocations.workspace_id", "payment_allocations.id"],
            name="fk_receipts_workspace_allocation",
            ondelete="RESTRICT",
        ),
        CheckConstraint("receipt_number <> ''", name="receipt_number_required"),
        CheckConstraint("status IN ('issued', 'voided')", name="status_allowed"),
        CheckConstraint(
            "status = 'issued' OR (voided_at IS NOT NULL AND void_reason IS NOT NULL)",
            name="void_fields_required",
        ),
        Index("ix_receipts_workspace_issued", "workspace_id", "issued_at"),
    )

    allocation_id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    receipt_number: Mapped[str] = mapped_column(Text, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="issued")
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    allocation: Mapped[PaymentAllocation] = relationship(
        back_populates="receipt",
        foreign_keys="[Receipt.workspace_id, Receipt.allocation_id]",
    )
