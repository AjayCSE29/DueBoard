from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DemoTemplateVersion(Base):
    """Immutable synthetic workspace template used to clone demo workspaces."""

    __tablename__ = "demo_template_versions"
    __table_args__ = (
        CheckConstraint("version <> ''", name="version_nonempty"),
        CheckConstraint("checksum ~ '^[0-9a-f]{64}$'", name="checksum_format"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_object"),
    )

    version: Mapped[str] = mapped_column(Text, primary_key=True)
    checksum: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DemoSession(Base):
    """Short-lived opaque demo session bound to one cloned synthetic workspace."""

    __tablename__ = "demo_sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_demo_sessions_token_hash"),
        UniqueConstraint("workspace_id", name="uq_demo_sessions_workspace_id"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_format"),
        CheckConstraint(
            "status IN ('active', 'revoked', 'expired', 'cleaned')", name="status_allowed"
        ),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at", name="revocation_after_creation"
        ),
        CheckConstraint(
            "status <> 'revoked' OR revoked_at IS NOT NULL", name="revocation_time_required"
        ),
        CheckConstraint("created_ip_hash ~ '^[0-9a-f]{64}$'", name="created_ip_hash_format"),
        CheckConstraint("cleanup_attempts >= 0", name="cleanup_attempts_non_negative"),
        Index("ix_demo_sessions_status_expires", "status", "expires_at"),
        Index(
            "ix_demo_sessions_created_ip_hash_created_at",
            "created_ip_hash",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    seed_version: Mapped[str] = mapped_column(
        Text,
        ForeignKey("demo_template_versions.version", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_ip_hash: Mapped[str] = mapped_column(Text, nullable=False)
    cleanup_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_cleanup_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class DemoIssuanceEvent(Base):
    """Per-IP issuance bucket used to enforce demo rate limits durably."""

    __tablename__ = "demo_issuance_events"
    __table_args__ = (
        UniqueConstraint(
            "ip_hash", "window_start", name="uq_demo_issuance_events_ip_hash_window_start"
        ),
        CheckConstraint("ip_hash ~ '^[0-9a-f]{64}$'", name="ip_hash_format"),
        CheckConstraint("issue_count >= 0", name="issue_count_non_negative"),
        Index("ix_demo_issuance_events_window_start", "window_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    ip_hash: Mapped[str] = mapped_column(Text, nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    issue_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
