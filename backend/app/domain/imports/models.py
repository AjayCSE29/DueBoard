from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin

if TYPE_CHECKING:
    from app.domain.reconciliation.models import ReconciliationCandidate


class StatementImport(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "statement_imports"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_statement_imports_workspace_id_id"),
        UniqueConstraint(
            "workspace_id", "file_sha256", name="uq_statement_imports_workspace_sha256"
        ),
        CheckConstraint("file_sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint(
            "status IN ('uploaded', 'previewed', 'committed', 'failed', 'cancelled')",
            name="status_allowed",
        ),
        CheckConstraint("row_count >= 0", name="row_count_non_negative"),
        CheckConstraint("accepted_count >= 0", name="accepted_count_non_negative"),
        CheckConstraint("rejected_count >= 0", name="rejected_count_non_negative"),
        CheckConstraint("duplicate_count >= 0", name="duplicate_count_non_negative"),
        CheckConstraint(
            "accepted_count + rejected_count <= row_count",
            name="counts_within_row_count",
        ),
        CheckConstraint(
            "original_filename <> '' AND char_length(original_filename) <= 255",
            name="filename_length",
        ),
        Index("ix_statement_imports_workspace_created", "workspace_id", "created_at"),
    )

    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="uploaded")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    transactions: Mapped[list[ImportedTransaction]] = relationship(
        back_populates="statement_import",
        passive_deletes=True,
    )


class ImportedTransaction(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, TimestampMixin, Base):
    __tablename__ = "imported_transactions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_imported_transactions_workspace_id_id"),
        ForeignKeyConstraint(
            ["workspace_id", "import_id"],
            ["statement_imports.workspace_id", "statement_imports.id"],
            name="fk_imported_transactions_workspace_import",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "duplicate_of_transaction_id"],
            ["imported_transactions.workspace_id", "imported_transactions.id"],
            name="fk_imported_transactions_workspace_duplicate",
            ondelete="NO ACTION",
        ),
        CheckConstraint("origin IN ('statement', 'manual')", name="origin_allowed"),
        CheckConstraint("direction IN ('credit', 'debit')", name="direction_allowed"),
        CheckConstraint(
            "status IN ('unmatched', 'candidate_found', 'needs_review', 'confirmed', "
            "'rejected', 'duplicate_or_already_allocated')",
            name="status_allowed",
        ),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint(
            "source_row_number IS NULL OR source_row_number > 0",
            name="source_row_positive",
        ),
        CheckConstraint(
            "dedupe_fingerprint IS NULL OR dedupe_fingerprint ~ '^[0-9a-f]{64}$'",
            name="fingerprint_format",
        ),
        CheckConstraint(
            "(origin = 'statement' AND import_id IS NOT NULL AND source_row_number IS NOT NULL "
            "AND dedupe_fingerprint IS NOT NULL AND created_by IS NULL) OR "
            "(origin = 'manual' AND import_id IS NULL AND source_row_number IS NULL "
            "AND dedupe_fingerprint IS NULL AND created_by IS NOT NULL)",
            name="origin_fields",
        ),
        CheckConstraint(
            "description_raw IS NULL OR char_length(description_raw) <= 2000",
            name="description_length",
        ),
        Index(
            "uq_imported_transactions_import_source_row",
            "import_id",
            "source_row_number",
            unique=True,
            postgresql_where=text("import_id IS NOT NULL"),
        ),
        Index(
            "ix_imported_transactions_workspace_status_date", "workspace_id", "status", "txn_date"
        ),
        Index(
            "ix_imported_transactions_workspace_fingerprint", "workspace_id", "dedupe_fingerprint"
        ),
        Index(
            "ix_imported_transactions_workspace_amount_date",
            "workspace_id",
            "amount_paise",
            "txn_date",
        ),
    )

    origin: Mapped[str] = mapped_column(Text, nullable=False, default="statement")
    import_id: Mapped[uuid.UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False, default="credit")
    reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_normalized: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedupe_fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    duplicate_of_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="unmatched")

    statement_import: Mapped[StatementImport | None] = relationship(
        back_populates="transactions",
        foreign_keys="[ImportedTransaction.workspace_id, ImportedTransaction.import_id]",
    )
    candidates: Mapped[list[ReconciliationCandidate]] = relationship(
        back_populates="transaction",
        foreign_keys=(
            "[ReconciliationCandidate.workspace_id, ReconciliationCandidate.transaction_id]"
        ),
        passive_deletes=True,
    )


from app.domain.reconciliation.models import ReconciliationCandidate  # noqa: E402
