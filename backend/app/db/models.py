"""Import every ORM model so Alembic and SQLAlchemy share one registry."""

from app.domain.ai.models import AgentRun
from app.domain.audit.models import AuditEvent
from app.domain.demo.models import DemoIssuanceEvent, DemoSession, DemoTemplateVersion
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.idempotency.models import IdempotencyKey
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.notifications.models import Reminder, ReminderObligation
from app.domain.outbox.models import OutboxEvent
from app.domain.payments.models import PaymentAllocation, Receipt
from app.domain.reconciliation.models import ReconciliationCandidate
from app.domain.students.models import Student

__all__ = [
    "AgentRun",
    "AuditEvent",
    "DemoIssuanceEvent",
    "DemoSession",
    "DemoTemplateVersion",
    "FeeObligation",
    "FeeStructure",
    "IdempotencyKey",
    "ImportedTransaction",
    "OutboxEvent",
    "PaymentAllocation",
    "Receipt",
    "ReconciliationCandidate",
    "Reminder",
    "ReminderObligation",
    "StatementImport",
    "Student",
    "Workspace",
    "WorkspaceMember",
]
