from __future__ import annotations

import argparse
import hashlib
import sys
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db import models as _models  # noqa: F401
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.reconciliation.models import ReconciliationCandidate
from app.domain.students.models import Student

DEMO_SEED_VERSION = "demo.v1"
DEMO_NAMESPACE = uuid.UUID("a1e9f0c2-6b4d-4f4a-9a6a-0e4f3f7c2d11")
DEMO_WORKSPACE_ID = uuid.uuid5(DEMO_NAMESPACE, "workspace")
DEMO_USER_ID = uuid.uuid5(DEMO_NAMESPACE, "owner")
DEMO_STUDENT_IDS = tuple(uuid.uuid5(DEMO_NAMESPACE, f"student-{index}") for index in range(3))
DEMO_STRUCTURE_IDS = tuple(uuid.uuid5(DEMO_NAMESPACE, f"structure-{index}") for index in range(3))
DEMO_OBLIGATION_IDS = tuple(uuid.uuid5(DEMO_NAMESPACE, f"obligation-{index}") for index in range(3))
DEMO_IMPORT_ID = uuid.uuid5(DEMO_NAMESPACE, "statement-import")
DEMO_TRANSACTION_IDS = (
    uuid.uuid5(DEMO_NAMESPACE, "transaction-1"),
    uuid.uuid5(DEMO_NAMESPACE, "transaction-2"),
)
DEMO_CANDIDATE_ID = uuid.uuid5(DEMO_NAMESPACE, "candidate-1")


@dataclass(frozen=True, slots=True)
class SeedResult:
    created: bool
    workspace_id: uuid.UUID
    seed_version: str
    student_count: int
    obligation_count: int
    transaction_count: int


def _fingerprint(parts: str) -> str:
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()


def _demo_counts(session: Session) -> SeedResult:
    return SeedResult(
        created=False,
        workspace_id=DEMO_WORKSPACE_ID,
        seed_version=DEMO_SEED_VERSION,
        student_count=int(
            session.scalar(
                select(func.count())
                .select_from(Student)
                .where(Student.workspace_id == DEMO_WORKSPACE_ID)
            )
            or 0
        ),
        obligation_count=int(
            session.scalar(
                select(func.count())
                .select_from(FeeObligation)
                .where(FeeObligation.workspace_id == DEMO_WORKSPACE_ID)
            )
            or 0
        ),
        transaction_count=int(
            session.scalar(
                select(func.count())
                .select_from(ImportedTransaction)
                .where(ImportedTransaction.workspace_id == DEMO_WORKSPACE_ID)
            )
            or 0
        ),
    )


def seed_demo_workspace(session: Session, *, reset: bool = False) -> SeedResult:
    """Create or reset the deterministic synthetic demo workspace.

    This function must be invoked with the migration role, never the runtime app
    role. RLS intentionally hides demo rows from ordinary tenant access.
    """
    existing = session.get(Workspace, DEMO_WORKSPACE_ID)
    if existing is not None and not reset:
        if existing.demo_seed_version != DEMO_SEED_VERSION:
            raise RuntimeError("Demo workspace exists with a different seed version; use --reset.")
        return _demo_counts(session)

    if existing is not None:
        session.delete(existing)
        session.flush()

    workspace = Workspace(
        id=DEMO_WORKSPACE_ID,
        name="DueBoard Demo (Synthetic)",
        timezone="Asia/Kolkata",
        currency="INR",
        is_demo=True,
        demo_seed_version=DEMO_SEED_VERSION,
        created_by=DEMO_USER_ID,
    )
    session.add(workspace)
    session.add(
        WorkspaceMember(
            workspace_id=DEMO_WORKSPACE_ID,
            user_id=DEMO_USER_ID,
            role="owner",
        )
    )

    students = [
        Student(
            id=DEMO_STUDENT_IDS[0],
            workspace_id=DEMO_WORKSPACE_ID,
            display_name="Demo Student A",
            status="active",
        ),
        Student(
            id=DEMO_STUDENT_IDS[1],
            workspace_id=DEMO_WORKSPACE_ID,
            display_name="Demo Student B",
            status="active",
        ),
        Student(
            id=DEMO_STUDENT_IDS[2],
            workspace_id=DEMO_WORKSPACE_ID,
            display_name="Demo Student C",
            status="active",
        ),
    ]
    session.add_all(students)

    amounts = (450_000, 500_000, 600_000)
    for index, student in enumerate(students):
        session.add(
            FeeStructure(
                id=DEMO_STRUCTURE_IDS[index],
                workspace_id=DEMO_WORKSPACE_ID,
                student_id=student.id,
                amount_paise=amounts[index],
                cadence="monthly",
                due_day=5,
                start_date=date(2026, 1, 1),
                end_date=None,
                is_active=True,
            )
        )
        session.add(
            FeeObligation(
                id=DEMO_OBLIGATION_IDS[index],
                workspace_id=DEMO_WORKSPACE_ID,
                student_id=student.id,
                fee_structure_id=DEMO_STRUCTURE_IDS[index],
                period_start=date(2026, 1, 1),
                period_end=date(2026, 1, 31),
                due_date=date(2026, 1, 5),
                amount_paise=amounts[index],
                lifecycle_status="active",
            )
        )

    statement_import = StatementImport(
        id=DEMO_IMPORT_ID,
        workspace_id=DEMO_WORKSPACE_ID,
        original_filename="synthetic-demo-statement.csv",
        storage_path=None,
        file_sha256=hashlib.sha256(b"dueboard-demo-statement-v1").hexdigest(),
        status="committed",
        row_count=2,
        accepted_count=2,
        rejected_count=0,
        duplicate_count=0,
        created_by=DEMO_USER_ID,
    )
    session.add(statement_import)

    transactions = [
        ImportedTransaction(
            id=DEMO_TRANSACTION_IDS[0],
            workspace_id=DEMO_WORKSPACE_ID,
            origin="statement",
            import_id=DEMO_IMPORT_ID,
            source_row_number=1,
            txn_date=date(2026, 1, 3),
            amount_paise=450_000,
            direction="credit",
            reference="DEMO-UPI-001",
            description_raw="Synthetic demo payment A",
            description_normalized="synthetic demo payment a",
            dedupe_fingerprint=_fingerprint("2026-01-03|450000|credit|DEMO-UPI-001"),
            status="candidate_found",
        ),
        ImportedTransaction(
            id=DEMO_TRANSACTION_IDS[1],
            workspace_id=DEMO_WORKSPACE_ID,
            origin="statement",
            import_id=DEMO_IMPORT_ID,
            source_row_number=2,
            txn_date=date(2026, 1, 4),
            amount_paise=500_000,
            direction="credit",
            reference="DEMO-UPI-002",
            description_raw="Synthetic demo payment B",
            description_normalized="synthetic demo payment b",
            dedupe_fingerprint=_fingerprint("2026-01-04|500000|credit|DEMO-UPI-002"),
            status="candidate_found",
        ),
    ]
    session.add_all(transactions)
    session.add(
        ReconciliationCandidate(
            id=DEMO_CANDIDATE_ID,
            workspace_id=DEMO_WORKSPACE_ID,
            transaction_id=DEMO_TRANSACTION_IDS[0],
            obligation_id=DEMO_OBLIGATION_IDS[0],
            score=82,
            score_version="recon.v1",
            signals={"amount_exact": True, "date_within_window": True, "synthetic": True},
            status="suggested",
        )
    )
    session.flush()
    result = _demo_counts(session)
    return SeedResult(
        created=True,
        workspace_id=result.workspace_id,
        seed_version=result.seed_version,
        student_count=result.student_count,
        obligation_count=result.obligation_count,
        transaction_count=result.transaction_count,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed or reset the synthetic DueBoard demo.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete and recreate only the designated demo workspace.",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    if settings.environment == "production":
        print("Refusing to seed demo data in production.", file=sys.stderr)
        return 1
    if not settings.migration_database_url:
        print("MIGRATION_DATABASE_URL is required to seed the demo.", file=sys.stderr)
        return 1

    engine = create_engine(settings.migration_database_url, poolclass=NullPool)
    try:
        with Session(engine) as session, session.begin():
            result = seed_demo_workspace(session, reset=args.reset)
    finally:
        engine.dispose()

    print(
        f"Demo workspace {result.workspace_id} "
        f"({result.seed_version}) students={result.student_count} "
        f"obligations={result.obligation_count} "
        f"transactions={result.transaction_count} "
        f"created={result.created}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
