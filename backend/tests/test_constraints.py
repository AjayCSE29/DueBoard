from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.idempotency.models import IdempotencyKey
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.notifications.models import Reminder, ReminderObligation
from app.domain.payments.models import PaymentAllocation, Receipt
from app.domain.reconciliation.models import ReconciliationCandidate
from app.domain.students.models import Student
from tests.integration_helpers import TwoTenants


def integrity_error(session: Session, entity: object) -> None:
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(entity)
        session.flush()


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def test_positive_amounts_are_enforced(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        FeeStructure(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            amount_paise=0,
            cadence="monthly",
            due_day=5,
            start_date=date(2026, 3, 1),
        ),
    )
    integrity_error(
        migrator_session,
        FeeObligation(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            fee_structure_id=None,
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
            due_date=date(2026, 3, 5),
            amount_paise=-1,
        ),
    )
    integrity_error(
        migrator_session,
        ImportedTransaction(
            workspace_id=a.workspace_id,
            origin="manual",
            import_id=None,
            source_row_number=None,
            txn_date=date(2026, 3, 1),
            amount_paise=0,
            direction="credit",
            dedupe_fingerprint=None,
            created_by=a.user_id,
            status="unmatched",
        ),
    )
    integrity_error(
        migrator_session,
        PaymentAllocation(
            workspace_id=a.workspace_id,
            transaction_id=a.transaction_id,
            obligation_id=a.obligation_id,
            amount_paise=0,
            confirmed_by=a.user_id,
            confirmed_at=datetime.now(UTC),
            status="posted",
        ),
    )


def test_invalid_lifecycle_values_are_enforced(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        WorkspaceMember(
            workspace_id=a.workspace_id,
            user_id=uuid.uuid4(),
            role="root",
        ),
    )
    integrity_error(
        migrator_session,
        Student(
            workspace_id=a.workspace_id,
            display_name="Bad status",
            status="inactive",
        ),
    )
    integrity_error(
        migrator_session,
        FeeStructure(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            amount_paise=100,
            cadence="weekly",
            due_day=5,
            start_date=date(2026, 3, 1),
        ),
    )
    integrity_error(
        migrator_session,
        FeeStructure(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            amount_paise=100,
            cadence="monthly",
            due_day=29,
            start_date=date(2026, 3, 1),
        ),
    )
    integrity_error(
        migrator_session,
        Workspace(
            name="Bad currency",
            timezone="Asia/Kolkata",
            currency="USD",
            is_demo=False,
            demo_seed_version=None,
            created_by=a.user_id,
        ),
    )


def test_period_and_demo_constraints(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        FeeObligation(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            fee_structure_id=None,
            period_start=date(2026, 4, 30),
            period_end=date(2026, 4, 1),
            due_date=date(2026, 4, 5),
            amount_paise=100,
        ),
    )
    integrity_error(
        migrator_session,
        Workspace(
            name="Demo without version",
            timezone="Asia/Kolkata",
            currency="INR",
            is_demo=True,
            demo_seed_version=None,
            created_by=a.user_id,
        ),
    )


def test_statement_checksum_is_unique_per_workspace(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    integrity_error(
        migrator_session,
        StatementImport(
            workspace_id=a.workspace_id,
            original_filename="duplicate.csv",
            file_sha256=sha("A-statement"),
            status="uploaded",
            row_count=0,
            accepted_count=0,
            rejected_count=0,
            duplicate_count=0,
            created_by=a.user_id,
        ),
    )
    # The same checksum is allowed in a different workspace.
    migrator_session.add(
        StatementImport(
            workspace_id=b.workspace_id,
            original_filename="same-checksum-other-workspace.csv",
            file_sha256=sha("A-statement"),
            status="uploaded",
            row_count=0,
            accepted_count=0,
            rejected_count=0,
            duplicate_count=0,
            created_by=b.user_id,
        )
    )
    migrator_session.flush()


def test_source_row_and_origin_constraints(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        ImportedTransaction(
            workspace_id=a.workspace_id,
            origin="statement",
            import_id=a.import_id,
            source_row_number=1,
            txn_date=date(2026, 3, 1),
            amount_paise=100,
            direction="credit",
            dedupe_fingerprint=sha("duplicate-source-row"),
            status="unmatched",
        ),
    )
    integrity_error(
        migrator_session,
        ImportedTransaction(
            workspace_id=a.workspace_id,
            origin="manual",
            import_id=None,
            source_row_number=None,
            txn_date=date(2026, 3, 1),
            amount_paise=100,
            direction="credit",
            dedupe_fingerprint=sha("manual-with-fingerprint"),
            created_by=a.user_id,
            status="unmatched",
        ),
    )


def test_allocation_receipt_candidate_and_idempotency_uniqueness(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        PaymentAllocation(
            workspace_id=a.workspace_id,
            transaction_id=a.transaction_id,
            obligation_id=a.obligation_id,
            amount_paise=100,
            confirmed_by=a.user_id,
            confirmed_at=datetime.now(UTC),
            status="posted",
        ),
    )
    integrity_error(
        migrator_session,
        Receipt(
            workspace_id=a.workspace_id,
            allocation_id=a.allocation_id,
            receipt_number="NEW-NUMBER",
            issued_at=datetime.now(UTC),
            snapshot={"x": True},
            status="issued",
        ),
    )
    integrity_error(
        migrator_session,
        Receipt(
            workspace_id=a.workspace_id,
            allocation_id=seeded_tenants.b.allocation_id,
            receipt_number="RCPT-A-1",
            issued_at=datetime.now(UTC),
            snapshot={"x": True},
            status="issued",
        ),
    )
    integrity_error(
        migrator_session,
        ReconciliationCandidate(
            workspace_id=a.workspace_id,
            transaction_id=a.transaction_id,
            obligation_id=a.obligation_id,
            score=50,
            score_version="test.v1",
            signals={"x": True},
            status="suggested",
        ),
    )
    integrity_error(
        migrator_session,
        IdempotencyKey(
            workspace_id=a.workspace_id,
            key=a.idempotency_key,
            endpoint="/other",
            request_hash=sha("other"),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
    )


def test_audit_sequence_and_reminder_obligation_uniqueness(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        AuditEvent(
            workspace_id=a.workspace_id,
            sequence=1,
            actor_user_id=a.user_id,
            actor_type="user",
            action="duplicate.sequence",
            entity_type="student",
            entity_id=a.student_id,
        ),
    )
    integrity_error(
        migrator_session,
        ReminderObligation(
            workspace_id=a.workspace_id,
            reminder_id=a.reminder_id,
            obligation_id=a.obligation_id,
        ),
    )


def test_obligation_period_uniqueness_with_nullable_structure(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    integrity_error(
        migrator_session,
        FeeObligation(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            fee_structure_id=a.structure_id,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            due_date=date(2026, 1, 5),
            amount_paise=100,
        ),
    )
    migrator_session.add(
        FeeObligation(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            fee_structure_id=None,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            due_date=date(2026, 1, 5),
            amount_paise=100,
        )
    )
    migrator_session.flush()
    integrity_error(
        migrator_session,
        FeeObligation(
            workspace_id=a.workspace_id,
            student_id=a.student_id,
            fee_structure_id=None,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            due_date=date(2026, 1, 5),
            amount_paise=200,
        ),
    )


def test_cross_workspace_foreign_keys_are_rejected(
    seeded_tenants: TwoTenants,
    migrator_session: Session,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    invalid_entities: list[object] = [
        FeeStructure(
            workspace_id=a.workspace_id,
            student_id=b.student_id,
            amount_paise=100,
            cadence="monthly",
            due_day=5,
            start_date=date(2026, 5, 1),
        ),
        FeeObligation(
            workspace_id=a.workspace_id,
            student_id=b.student_id,
            fee_structure_id=None,
            period_start=date(2026, 5, 1),
            period_end=date(2026, 5, 31),
            due_date=date(2026, 5, 5),
            amount_paise=100,
        ),
        ImportedTransaction(
            workspace_id=a.workspace_id,
            origin="statement",
            import_id=b.import_id,
            source_row_number=77,
            txn_date=date(2026, 5, 1),
            amount_paise=100,
            direction="credit",
            dedupe_fingerprint=sha("cross-import"),
            status="unmatched",
        ),
        ReconciliationCandidate(
            workspace_id=a.workspace_id,
            transaction_id=b.transaction_id,
            obligation_id=a.obligation_id,
            score=50,
            score_version="cross.v1",
            signals={"cross": True},
            status="suggested",
        ),
        PaymentAllocation(
            workspace_id=a.workspace_id,
            transaction_id=b.transaction_id,
            obligation_id=a.obligation_id,
            amount_paise=100,
            confirmed_by=a.user_id,
            confirmed_at=datetime.now(UTC),
            status="posted",
        ),
        Receipt(
            workspace_id=a.workspace_id,
            allocation_id=b.allocation_id,
            receipt_number="CROSS-RECEIPT",
            issued_at=datetime.now(UTC),
            snapshot={"cross": True},
            status="issued",
        ),
        Reminder(
            workspace_id=a.workspace_id,
            student_id=b.student_id,
            body="Cross tenant reminder",
            status="drafted",
            channel="whatsapp_link",
            created_by=a.user_id,
        ),
        ReminderObligation(
            workspace_id=a.workspace_id,
            reminder_id=b.reminder_id,
            obligation_id=a.obligation_id,
        ),
    ]
    for entity in invalid_entities:
        integrity_error(migrator_session, entity)
