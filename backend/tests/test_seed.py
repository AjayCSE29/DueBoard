from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.seed import (
    DEMO_SEED_VERSION,
    DEMO_WORKSPACE_ID,
    main,
    seed_demo_workspace,
)
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.identity.models import Workspace
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.students.models import Student


@pytest.fixture
def other_workspace(migrator_engine: Engine) -> Iterator[uuid.UUID]:
    workspace_id = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add(
            Workspace(
                id=workspace_id,
                name="Unrelated Real Workspace",
                timezone="Asia/Kolkata",
                currency="INR",
                is_demo=False,
                demo_seed_version=None,
                created_by=uuid.uuid4(),
            )
        )
    try:
        yield workspace_id
    finally:
        with Session(migrator_engine) as session, session.begin():
            session.execute(delete(Workspace).where(Workspace.id == workspace_id))


def test_seed_is_idempotent_and_versioned(migrator_engine: Engine) -> None:
    with Session(migrator_engine) as session, session.begin():
        first = seed_demo_workspace(session, reset=True)
    assert first.created is True
    assert first.student_count == 3
    assert first.obligation_count == 3
    assert first.transaction_count == 2

    with Session(migrator_engine) as session, session.begin():
        second = seed_demo_workspace(session, reset=False)
    assert second.created is False
    assert second.student_count == 3
    assert second.obligation_count == 3
    assert second.transaction_count == 2

    with Session(migrator_engine) as session:
        workspace = session.get(Workspace, DEMO_WORKSPACE_ID)
        assert workspace is not None
        assert workspace.is_demo is True
        assert workspace.demo_seed_version == DEMO_SEED_VERSION
        assert workspace.name.startswith("DueBoard Demo")
        students = session.scalars(
            select(Student).where(Student.workspace_id == DEMO_WORKSPACE_ID)
        ).all()
        assert all(student.display_name.startswith("Demo Student") for student in students)
        assert all(
            student.contact_phone is None and student.contact_email is None for student in students
        )
        assert (
            session.scalar(
                select(StatementImport).where(StatementImport.workspace_id == DEMO_WORKSPACE_ID)
            )
            is not None
        )
        assert (
            len(
                session.scalars(
                    select(ImportedTransaction).where(
                        ImportedTransaction.workspace_id == DEMO_WORKSPACE_ID
                    )
                ).all()
            )
            == 2
        )


def test_reset_only_touches_demo_workspace(
    migrator_engine: Engine,
    other_workspace: uuid.UUID,
) -> None:
    with Session(migrator_engine) as session, session.begin():
        seed_demo_workspace(session, reset=True)
    with Session(migrator_engine) as session, session.begin():
        seed_demo_workspace(session, reset=True)

    with Session(migrator_engine) as session:
        assert session.get(Workspace, other_workspace) is not None
        assert session.get(Workspace, DEMO_WORKSPACE_ID) is not None
        assert (
            session.scalar(
                select(FeeObligation).where(FeeObligation.workspace_id == other_workspace)
            )
            is None
        )


def test_seed_refuses_changed_version_without_reset(migrator_engine: Engine) -> None:
    with Session(migrator_engine) as session, session.begin():
        seed_demo_workspace(session, reset=True)
    with Session(migrator_engine) as session, session.begin():
        workspace = session.get(Workspace, DEMO_WORKSPACE_ID)
        assert workspace is not None
        workspace.demo_seed_version = "different-version"
    with (
        Session(migrator_engine) as session,
        pytest.raises(RuntimeError, match="different seed version"),
        session.begin(),
    ):
        seed_demo_workspace(session, reset=False)


def test_cli_refuses_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.db.seed.get_settings",
        lambda: Settings(environment="production", migration_database_url="postgresql://x"),
    )
    assert main([]) == 1


def test_cli_requires_migration_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.db.seed.get_settings",
        lambda: Settings(environment="development", migration_database_url=None),
    )
    assert main([]) == 1


def test_seed_creates_expected_related_records(migrator_engine: Engine) -> None:
    with Session(migrator_engine) as session, session.begin():
        seed_demo_workspace(session, reset=True)

    with Session(migrator_engine) as session:
        assert (
            len(
                session.scalars(
                    select(FeeStructure).where(FeeStructure.workspace_id == DEMO_WORKSPACE_ID)
                ).all()
            )
            == 3
        )
        assert (
            len(
                session.scalars(
                    select(FeeObligation).where(FeeObligation.workspace_id == DEMO_WORKSPACE_ID)
                ).all()
            )
            == 3
        )
