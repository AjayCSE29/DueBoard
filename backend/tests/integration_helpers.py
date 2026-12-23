from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.domain.ai.models import AgentRun
from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.idempotency.models import IdempotencyKey
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.notifications.models import Reminder, ReminderObligation
from app.domain.outbox.models import OutboxEvent
from app.domain.payments.models import PaymentAllocation, Receipt
from app.domain.reconciliation.models import ReconciliationCandidate
from app.domain.students.models import Student

WORKSPACE_TABLE_NAMES = (
    "students",
    "fee_structures",
    "fee_obligations",
    "statement_imports",
    "imported_transactions",
    "reconciliation_candidates",
    "payment_allocations",
    "receipts",
    "reminders",
    "reminder_obligations",
    "audit_events",
    "outbox_events",
    "agent_runs",
    "idempotency_keys",
)

ALL_TENANT_TABLES = ("workspaces", "workspace_members", *WORKSPACE_TABLE_NAMES)


@dataclass(frozen=True)
class TenantSeed:
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    member_id: uuid.UUID
    student_id: uuid.UUID
    structure_id: uuid.UUID
    obligation_id: uuid.UUID
    import_id: uuid.UUID
    transaction_id: uuid.UUID
    candidate_id: uuid.UUID
    allocation_id: uuid.UUID
    receipt_id: uuid.UUID
    reminder_id: uuid.UUID
    reminder_obligation_id: uuid.UUID
    audit_id: uuid.UUID
    outbox_id: uuid.UUID
    agent_run_id: uuid.UUID
    idempotency_key: str

    @property
    def row_ids(self) -> dict[str, uuid.UUID]:
        return {
            "workspaces": self.workspace_id,
            "workspace_members": self.member_id,
            "students": self.student_id,
            "fee_structures": self.structure_id,
            "fee_obligations": self.obligation_id,
            "statement_imports": self.import_id,
            "imported_transactions": self.transaction_id,
            "reconciliation_candidates": self.candidate_id,
            "payment_allocations": self.allocation_id,
            "receipts": self.receipt_id,
            "reminders": self.reminder_id,
            "reminder_obligations": self.reminder_obligation_id,
            "audit_events": self.audit_id,
            "outbox_events": self.outbox_id,
            "agent_runs": self.agent_run_id,
        }


@dataclass(frozen=True)
class TwoTenants:
    a: TenantSeed
    b: TenantSeed


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def create_tenant(session: Session, label: str, *, partial: bool) -> TenantSeed:
    workspace_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)
    period_start = date(2026, 1, 1)
    period_end = date(2026, 1, 31)
    obligation_amount = 450_000 if partial else 600_000
    allocation_amount = 200_000 if partial else obligation_amount

    workspace = Workspace(
        id=workspace_id,
        name=f"Test Workspace {label}",
        timezone="Asia/Kolkata",
        currency="INR",
        is_demo=False,
        demo_seed_version=None,
        created_by=user_id,
    )
    member = WorkspaceMember(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        user_id=user_id,
        role="owner",
    )
    student = Student(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        display_name=f"Test Student {label}",
        status="active",
    )
    structure = FeeStructure(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        student_id=student.id,
        amount_paise=obligation_amount,
        cadence="monthly",
        due_day=5,
        start_date=period_start,
        end_date=None,
        is_active=True,
    )
    obligation = FeeObligation(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        student_id=student.id,
        fee_structure_id=structure.id,
        period_start=period_start,
        period_end=period_end,
        due_date=date(2026, 1, 5),
        amount_paise=obligation_amount,
        lifecycle_status="active",
    )
    statement_import = StatementImport(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        original_filename=f"{label.lower()}-statement.csv",
        storage_path=None,
        file_sha256=_sha(f"{label}-statement"),
        status="committed",
        row_count=1,
        accepted_count=1,
        rejected_count=0,
        duplicate_count=0,
        created_by=user_id,
        committed_at=now,
    )
    transaction = ImportedTransaction(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        origin="statement",
        import_id=statement_import.id,
        source_row_number=1,
        txn_date=date(2026, 1, 3),
        amount_paise=allocation_amount,
        direction="credit",
        reference=f"{label}-UPI-1",
        description_raw=f"Test payment {label}",
        description_normalized=f"test payment {label.lower()}",
        dedupe_fingerprint=_sha(f"{label}-transaction"),
        created_by=None,
        status="confirmed",
    )
    candidate = ReconciliationCandidate(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        transaction_id=transaction.id,
        obligation_id=obligation.id,
        score=90,
        score_version="test.v1",
        signals={"amount_exact": True, "test": True},
        status="confirmed",
        reviewed_by=user_id,
        reviewed_at=now,
    )
    allocation = PaymentAllocation(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        transaction_id=transaction.id,
        obligation_id=obligation.id,
        amount_paise=allocation_amount,
        confirmed_by=user_id,
        confirmed_at=now,
        status="posted",
        idempotency_key=f"confirm-{label.lower()}-0001",
    )
    receipt = Receipt(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        allocation_id=allocation.id,
        receipt_number=f"RCPT-{label}-1",
        issued_at=now,
        snapshot={"amount_paise": allocation_amount, "student": student.display_name},
        status="issued",
    )
    reminder = Reminder(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        student_id=student.id,
        body=f"Synthetic reminder for {label}",
        status="drafted",
        channel="whatsapp_link",
        created_by=user_id,
    )
    reminder_obligation = ReminderObligation(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        reminder_id=reminder.id,
        obligation_id=obligation.id,
    )
    audit = AuditEvent(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        sequence=1,
        actor_user_id=user_id,
        actor_type="user",
        action="test.seeded",
        entity_type="student",
        entity_id=student.id,
        after_state={"synthetic": True},
        metadata_json={"label": label},
    )
    outbox = OutboxEvent(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        aggregate_type="student",
        aggregate_id=student.id,
        event_type="student.created",
        payload={"student_id": str(student.id)},
        attempts=0,
    )
    agent_run = AgentRun(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        agent_name="test-agent",
        prompt_version="test.v1",
        task_type="test",
        model="test-model",
        status="succeeded",
        input_hash=_sha(f"{label}-input"),
        output_hash=_sha(f"{label}-output"),
        input_tokens=10,
        output_tokens=5,
        latency_ms=25,
    )
    idempotency = IdempotencyKey(
        workspace_id=workspace_id,
        key=f"seed-{label.lower()}-key-1",
        endpoint="/test",
        request_hash=_sha(f"{label}-request"),
        response_status=200,
        response_body={"ok": True},
        expires_at=now + timedelta(hours=1),
    )

    session.add_all([workspace, member])
    session.flush()
    session.add_all([student, structure, obligation])
    session.flush()
    session.add(statement_import)
    session.flush()
    session.add(transaction)
    session.flush()
    session.add_all(
        [
            candidate,
            allocation,
            receipt,
            reminder,
            reminder_obligation,
            audit,
            outbox,
            agent_run,
            idempotency,
        ]
    )
    session.flush()
    return TenantSeed(
        workspace_id=workspace_id,
        user_id=user_id,
        member_id=member.id,
        student_id=student.id,
        structure_id=structure.id,
        obligation_id=obligation.id,
        import_id=statement_import.id,
        transaction_id=transaction.id,
        candidate_id=candidate.id,
        allocation_id=allocation.id,
        receipt_id=receipt.id,
        reminder_id=reminder.id,
        reminder_obligation_id=reminder_obligation.id,
        audit_id=audit.id,
        outbox_id=outbox.id,
        agent_run_id=agent_run.id,
        idempotency_key=idempotency.key,
    )


def create_two_tenants(session: Session) -> TwoTenants:
    tenant_a = create_tenant(session, "A", partial=True)
    tenant_b = create_tenant(session, "B", partial=False)
    return TwoTenants(a=tenant_a, b=tenant_b)


def delete_tenants(session: Session, tenants: TwoTenants) -> None:
    session.execute(
        delete(Workspace).where(Workspace.id.in_([tenants.a.workspace_id, tenants.b.workspace_id]))
    )
