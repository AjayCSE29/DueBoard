from __future__ import annotations

from enum import StrEnum


class WorkspaceRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    TUTOR = "tutor"
    VIEWER = "viewer"


class Capability(StrEnum):
    VIEW_WORKSPACE = "view_workspace"
    MANAGE_WORKSPACE = "manage_workspace"
    MANAGE_MEMBERS = "manage_members"
    MANAGE_STUDENTS = "manage_students"
    MANAGE_FEES = "manage_fees"
    MANAGE_IMPORTS = "manage_imports"
    MANAGE_RECONCILIATION = "manage_reconciliation"
    MANAGE_REMINDERS = "manage_reminders"
    VIEW_AUDIT = "view_audit"
    VIEW_MEMBERS = "view_members"
    MANAGE_AI = "manage_ai"


class StudentStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class FeeCadence(StrEnum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    CUSTOM = "custom"


class ObligationLifecycle(StrEnum):
    ACTIVE = "active"
    WAIVED = "waived"
    CANCELLED = "cancelled"


class ImportStatus(StrEnum):
    UPLOADED = "uploaded"
    PREVIEWED = "previewed"
    COMMITTED = "committed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TransactionOrigin(StrEnum):
    STATEMENT = "statement"
    MANUAL = "manual"


class TransactionDirection(StrEnum):
    CREDIT = "credit"
    DEBIT = "debit"


class TransactionStatus(StrEnum):
    UNMATCHED = "unmatched"
    CANDIDATE_FOUND = "candidate_found"
    NEEDS_REVIEW = "needs_review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    DUPLICATE_OR_ALREADY_ALLOCATED = "duplicate_or_already_allocated"


class CandidateStatus(StrEnum):
    SUGGESTED = "suggested"
    NEEDS_REVIEW = "needs_review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class AllocationStatus(StrEnum):
    POSTED = "posted"
    REVERSED = "reversed"


class ReceiptStatus(StrEnum):
    ISSUED = "issued"
    VOIDED = "voided"


class ReminderStatus(StrEnum):
    DRAFTED = "drafted"
    LINK_OPENED = "link_opened"
    MARKED_SENT_BY_USER = "marked_sent_by_user"
    CANCELLED = "cancelled"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    WORKER = "worker"


class AgentRunStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
