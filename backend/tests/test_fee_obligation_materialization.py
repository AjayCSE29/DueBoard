from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.types import AuthenticatedUser
from app.core.config import Settings
from app.core.errors import AppError
from app.db.context import set_user_context, set_workspace_context
from app.domain.audit.models import AuditEvent
from app.domain.fees.materialization import (
    MaterializationResult,
    materialize_fee_obligations,
)
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.fees.service import activate_fee_structure, deactivate_fee_structure
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.students.models import Student
from tests.integration_helpers import TenantSeed, TwoTenants


def authenticate(app: FastAPI, user_id: uuid.UUID) -> None:
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=user_id)


def _set_role(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            update(WorkspaceMember)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
            .values(role=role)
        )


def _create_structure(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
    amount_paise: int = 450_000,
    cadence: str = "monthly",
    due_day: int = 5,
    start_date: date = date(2026, 1, 1),
    end_date: date | None = None,
    is_active: bool = True,
) -> uuid.UUID:
    with Session(engine) as session, session.begin():
        structure = FeeStructure(
            workspace_id=workspace_id,
            student_id=student_id,
            amount_paise=amount_paise,
            cadence=cadence,
            due_day=due_day,
            start_date=start_date,
            end_date=end_date,
            is_active=is_active,
        )
        session.add(structure)
        session.flush()
        return structure.id


def _insert_obligation(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
    period_start: date,
    period_end: date,
    due_date: date,
    amount_paise: int = 450_000,
    lifecycle_status: str = "active",
    waived_reason: str | None = None,
) -> uuid.UUID:
    with Session(engine) as session, session.begin():
        obligation = FeeObligation(
            workspace_id=workspace_id,
            student_id=student_id,
            fee_structure_id=fee_structure_id,
            period_start=period_start,
            period_end=period_end,
            due_date=due_date,
            amount_paise=amount_paise,
            lifecycle_status=lifecycle_status,
            waived_reason=waived_reason,
        )
        session.add(obligation)
        session.flush()
        return obligation.id


def _insert_activation_event(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
    created_at: datetime,
) -> None:
    with Session(engine) as session, session.begin():
        sequence = (
            int(
                session.scalar(
                    select(func.coalesce(func.max(AuditEvent.sequence), 0)).where(
                        AuditEvent.workspace_id == workspace_id
                    )
                )
                or 0
            )
            + 1
        )
        session.add(
            AuditEvent(
                workspace_id=workspace_id,
                sequence=sequence,
                actor_user_id=user_id,
                actor_type="user",
                action="fee_structure.activated",
                entity_type="fee_structure",
                entity_id=fee_structure_id,
                before_state={"is_active": False},
                after_state={"is_active": True},
                created_at=created_at,
            )
        )


def _materialize(
    engine: Engine,
    seed: TenantSeed,
    fee_structure_id: uuid.UUID,
    *,
    now: datetime,
    workspace_timezone: str = "Asia/Kolkata",
    actor_role: str = "owner",
    trigger: str = "user_api",
) -> MaterializationResult:
    with Session(engine) as session, session.begin():
        set_user_context(session, seed.user_id)
        set_workspace_context(session, seed.workspace_id)
        return materialize_fee_obligations(
            session,
            workspace_id=seed.workspace_id,
            workspace_timezone=workspace_timezone,
            actor=AuthenticatedUser(user_id=seed.user_id),
            actor_role=actor_role,
            fee_structure_id=fee_structure_id,
            now=now,
            trigger=trigger,
        )


def _obligations_for(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
) -> list[FeeObligation]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(FeeObligation)
                .where(
                    FeeObligation.workspace_id == workspace_id,
                    FeeObligation.fee_structure_id == fee_structure_id,
                )
                .order_by(FeeObligation.period_start, FeeObligation.period_end)
            ).all()
        )


def _materialization_audit(engine: Engine, workspace_id: uuid.UUID) -> list[AuditEvent]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.workspace_id == workspace_id,
                    AuditEvent.action == "fee_obligation.materialized",
                )
                .order_by(AuditEvent.sequence)
            ).all()
        )


@contextmanager
def _app_role_connection(
    engine: Engine,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None,
) -> Iterator[Connection]:
    with engine.connect() as connection, connection.begin():
        connection.execute(
            text("SELECT set_config('app.current_user_id', :value, true)"),
            {"value": str(user_id)},
        )
        if workspace_id is not None:
            connection.execute(
                text("SELECT set_config('app.current_workspace_id', :value, true)"),
                {"value": str(workspace_id)},
            )
        yield connection


def test_materialize_current_and_next_monthly_is_idempotent(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    now = datetime(2026, 1, 15, 12, tzinfo=UTC)

    first = _materialize(app_engine, a, structure_id, now=now)
    assert first.policy_version == "calendar-v1"
    assert first.workspace_timezone == "Asia/Kolkata"
    assert first.skipped_reason is None
    assert [(item.period_start, item.period_end, item.due_date) for item in first.inserted] == [
        (date(2026, 1, 1), date(2026, 1, 31), date(2026, 1, 5)),
        (date(2026, 2, 1), date(2026, 2, 28), date(2026, 2, 5)),
    ]
    assert all(item.amount_paise == 450_000 for item in first.inserted)
    assert first.existing == []
    assert first.overlaps == []
    assert first.partial_periods == []

    obligations = _obligations_for(
        migrator_engine,
        workspace_id=a.workspace_id,
        fee_structure_id=structure_id,
    )
    assert len(obligations) == 2
    assert all(obligation.lifecycle_status == "active" for obligation in obligations)
    with Session(migrator_engine) as session:
        balances = session.execute(
            text(
                "SELECT settlement_status, paid_paise, outstanding_paise "
                "FROM fee_obligation_balances "
                "WHERE workspace_id = :workspace_id AND fee_structure_id = :structure_id "
                "ORDER BY period_start"
            ),
            {"workspace_id": a.workspace_id, "structure_id": structure_id},
        ).all()
    assert [(row.settlement_status, row.paid_paise, row.outstanding_paise) for row in balances] == [
        ("pending", 0, 450_000),
        ("pending", 0, 450_000),
    ]
    audit = _materialization_audit(migrator_engine, a.workspace_id)
    assert len(audit) == 2
    assert all(event.actor_user_id == a.user_id for event in audit)
    assert all(event.entity_type == "fee_obligation" for event in audit)
    assert audit[0].metadata_json == {
        "period_policy_version": "calendar-v1",
        "trigger": "user_api",
        "operation_id": str(first.operation_id),
    }
    assert audit[0].after_state is not None
    assert audit[0].after_state["fee_structure_id"] == str(structure_id)
    assert audit[0].after_state["amount_paise"] == 450_000
    assert audit[0].after_state["lifecycle_status"] == "active"

    second = _materialize(app_engine, a, structure_id, now=now)
    assert second.inserted == []
    assert len(second.existing) == 2
    assert second.overlaps == []
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 2


def test_mid_month_start_skips_partial_period(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 10),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert [(item.period_start, item.period_end) for item in result.inserted] == [
        (date(2026, 2, 1), date(2026, 2, 28))
    ]


def test_custom_cadence_skips_without_audit(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        cadence="custom",
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert result.skipped_reason == "custom"
    assert result.inserted == []
    assert (
        _obligations_for(
            migrator_engine, workspace_id=a.workspace_id, fee_structure_id=structure_id
        )
        == []
    )
    assert _materialization_audit(migrator_engine, a.workspace_id) == []


def test_inactive_structure_skips_and_preserves_obligations(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    with Session(migrator_engine) as session, session.begin():
        structure = session.get(FeeStructure, structure_id)
        assert structure is not None
        structure.is_active = False

    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 2, 15, 12, tzinfo=UTC),
    )
    assert result.skipped_reason == "inactive"
    assert result.inserted == []
    assert (
        len(
            _obligations_for(
                migrator_engine,
                workspace_id=a.workspace_id,
                fee_structure_id=structure_id,
            )
        )
        == 2
    )
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 2


def test_existing_obligation_with_different_amount_is_unchanged(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        amount_paise=450_000,
        start_date=date(2026, 1, 1),
    )
    existing_id = _insert_obligation(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        fee_structure_id=structure_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        due_date=date(2026, 1, 5),
        amount_paise=400_000,
    )

    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert [item.id for item in result.existing] == [existing_id]
    assert [(item.period_start, item.amount_paise) for item in result.inserted] == [
        (date(2026, 2, 1), 450_000)
    ]
    obligations = _obligations_for(
        migrator_engine,
        workspace_id=a.workspace_id,
        fee_structure_id=structure_id,
    )
    assert [(item.period_start, item.amount_paise) for item in obligations] == [
        (date(2026, 1, 1), 400_000),
        (date(2026, 2, 1), 450_000),
    ]
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 1


def test_existing_waived_and_cancelled_periods_are_not_revived(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    waived_id = _insert_obligation(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        fee_structure_id=structure_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        due_date=date(2026, 1, 5),
        lifecycle_status="waived",
        waived_reason="Synthetic waiver",
    )
    cancelled_id = _insert_obligation(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        fee_structure_id=structure_id,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        due_date=date(2026, 2, 5),
        lifecycle_status="cancelled",
    )

    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert result.inserted == []
    assert {item.id for item in result.existing} == {waived_id, cancelled_id}
    assert _materialization_audit(migrator_engine, a.workspace_id) == []
    obligations = _obligations_for(
        migrator_engine,
        workspace_id=a.workspace_id,
        fee_structure_id=structure_id,
    )
    by_id = {obligation.id: obligation for obligation in obligations}
    assert by_id[waived_id].lifecycle_status == "waived"
    assert by_id[waived_id].waived_reason == "Synthetic waiver"
    assert by_id[cancelled_id].lifecycle_status == "cancelled"


def test_monthly_to_quarterly_cadence_change_reports_overlap(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        cadence="monthly",
        start_date=date(2026, 1, 1),
    )
    first = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert len(first.inserted) == 2
    with Session(migrator_engine) as session, session.begin():
        structure = session.get(FeeStructure, structure_id)
        assert structure is not None
        structure.cadence = "quarterly"

    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 2, 15, 12, tzinfo=UTC),
    )
    assert result.skipped_reason is None
    assert [(item.period_start, item.period_end) for item in result.inserted] == [
        (date(2026, 4, 1), date(2026, 6, 30))
    ]
    assert len(result.overlaps) == 1
    overlap = result.overlaps[0]
    assert (overlap.candidate.period_start, overlap.candidate.period_end) == (
        date(2026, 1, 1),
        date(2026, 3, 31),
    )
    assert [item.period_start for item in overlap.existing] == [
        date(2026, 1, 1),
        date(2026, 2, 1),
    ]
    obligations = _obligations_for(
        migrator_engine,
        workspace_id=a.workspace_id,
        fee_structure_id=structure_id,
    )
    assert [obligation.period_start for obligation in obligations] == [
        date(2026, 1, 1),
        date(2026, 2, 1),
        date(2026, 4, 1),
    ]
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 3


def test_quarterly_to_monthly_cadence_change_reports_overlaps(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        cadence="quarterly",
        start_date=date(2026, 1, 1),
    )
    first = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 2, 15, 12, tzinfo=UTC),
    )
    assert len(first.inserted) == 2
    with Session(migrator_engine) as session, session.begin():
        structure = session.get(FeeStructure, structure_id)
        assert structure is not None
        structure.cadence = "monthly"

    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 2, 15, 12, tzinfo=UTC),
    )
    assert result.inserted == []
    assert len(result.overlaps) == 2
    assert [(item.candidate.period_start) for item in result.overlaps] == [
        date(2026, 2, 1),
        date(2026, 3, 1),
    ]
    assert (
        len(
            _obligations_for(
                migrator_engine, workspace_id=a.workspace_id, fee_structure_id=structure_id
            )
        )
        == 2
    )
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 2


def test_different_structures_for_same_student_may_overlap(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    first_structure = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    second_structure = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    first = _materialize(
        app_engine,
        a,
        first_structure,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    second = _materialize(
        app_engine,
        a,
        second_structure,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert len(first.inserted) == 2
    assert len(second.inserted) == 2
    assert second.overlaps == []


def test_reactivation_boundary_skips_current_period(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2025, 1, 1),
    )
    _insert_activation_event(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        fee_structure_id=structure_id,
        created_at=datetime(2026, 2, 20, 5, tzinfo=UTC),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 2, 25, 12, tzinfo=UTC),
    )
    assert [(item.period_start, item.period_end) for item in result.inserted] == [
        (date(2026, 3, 1), date(2026, 3, 31))
    ]


def test_reactivation_boundary_uses_workspace_timezone(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2025, 1, 1),
    )
    _insert_activation_event(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        fee_structure_id=structure_id,
        created_at=datetime(2026, 3, 1, 20, tzinfo=UTC),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 3, 31, 6, 30, tzinfo=UTC),
    )
    assert result.workspace_timezone == "Asia/Kolkata"
    assert [(item.period_start, item.period_end) for item in result.inserted] == [
        (date(2026, 4, 1), date(2026, 4, 30))
    ]
    assert [
        (item.period_start, item.period_end, item.reason) for item in result.partial_periods
    ] == [(date(2026, 3, 1), date(2026, 3, 31), "partial_start")]


def test_audit_failure_rolls_back_all_inserts(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr("app.domain.fees.materialization.record_audit_event", fail_audit)
    with pytest.raises(RuntimeError):
        _materialize(
            app_engine,
            a,
            structure_id,
            now=datetime(2026, 1, 15, 12, tzinfo=UTC),
        )

    assert (
        _obligations_for(
            migrator_engine,
            workspace_id=a.workspace_id,
            fee_structure_id=structure_id,
        )
        == []
    )
    assert _materialization_audit(migrator_engine, a.workspace_id) == []


def test_invalid_timezone_fails_safely(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    with pytest.raises(AppError) as exc_info:
        _materialize(
            app_engine,
            a,
            structure_id,
            now=datetime(2026, 1, 15, 12, tzinfo=UTC),
            workspace_timezone="Not/AZone",
        )
    assert exc_info.value.code == "workspace_timezone_invalid"
    assert (
        _obligations_for(
            migrator_engine,
            workspace_id=a.workspace_id,
            fee_structure_id=structure_id,
        )
        == []
    )
    assert _materialization_audit(migrator_engine, a.workspace_id) == []


def test_concurrent_materialization_inserts_once(
    app_engine: Engine,
    migrator_engine: Engine,
    integration_settings: Settings,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    barrier = threading.Barrier(2)
    results: dict[str, MaterializationResult] = {}
    errors: list[BaseException] = []
    now = datetime(2026, 1, 15, 12, tzinfo=UTC)

    def run(key: str) -> None:
        try:
            barrier.wait(timeout=10)
            results[key] = _materialize(engine, a, structure_id, now=now)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first_thread = threading.Thread(target=run, args=("first",))
    second_thread = threading.Thread(target=run, args=("second",))
    try:
        first_thread.start()
        second_thread.start()
        first_thread.join(timeout=15)
        second_thread.join(timeout=15)
    finally:
        engine.dispose()

    assert not first_thread.is_alive()
    assert not second_thread.is_alive()
    if errors:
        raise errors[0]
    assert set(results) == {"first", "second"}
    assert sum(len(result.inserted) for result in results.values()) == 2
    assert sum(len(result.existing) for result in results.values()) == 2
    obligations = _obligations_for(
        migrator_engine,
        workspace_id=a.workspace_id,
        fee_structure_id=structure_id,
    )
    assert len(obligations) == 2
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 2


def test_materialization_rls_isolates_app_role(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )

    with _app_role_connection(
        app_engine, user_id=a.user_id, workspace_id=a.workspace_id
    ) as connection:
        assert connection.scalar(text("SELECT current_user")) == "dueboard_app"
        assert (
            connection.scalar(
                text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
            is False
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM fee_obligations "
                    "WHERE workspace_id = :workspace_id AND fee_structure_id = :structure_id"
                ),
                {"workspace_id": a.workspace_id, "structure_id": structure_id},
            )
            == 2
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fee_obligations WHERE workspace_id = :workspace_id"),
                {"workspace_id": b.workspace_id},
            )
            == 0
        )
    with _app_role_connection(app_engine, user_id=a.user_id, workspace_id=None) as connection:
        assert connection.scalar(text("SELECT count(*) FROM fee_obligations")) == 0


def test_materialize_endpoint_roles_and_repeat(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2000, 1, 1),
    )
    url = f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"

    first = api_client.post(url)
    second = api_client.post(url)

    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["policy_version"] == "calendar-v1"
    assert first_body["workspace_timezone"] == "Asia/Kolkata"
    assert first_body["skipped_reason"] is None
    assert len(first_body["inserted_obligations"]) == 2
    assert first_body["existing_periods"] == []
    assert first_body["overlapping_periods"] == []
    assert first_body["partial_periods"] == []
    assert first_body["summary"] == {"inserted": 2, "existing": 0, "overlapping": 0}
    assert all(item["lifecycle_status"] == "active" for item in first_body["inserted_obligations"])

    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["inserted_obligations"] == []
    assert len(second_body["existing_periods"]) == 2
    assert all(item["status"] == "existing" for item in second_body["existing_periods"])
    assert second_body["summary"] == {"inserted": 0, "existing": 2, "overlapping": 0}
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 2


@pytest.mark.parametrize("role", ["owner", "admin", "tutor"])
def test_materialize_endpoint_writer_roles(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
    role: str,
) -> None:
    a = seeded_tenants.a
    _set_role(migrator_engine, workspace_id=a.workspace_id, user_id=a.user_id, role=role)
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2000, 1, 1),
    )
    response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    )
    assert response.status_code == 200


def test_materialize_endpoint_viewer_is_forbidden(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    _set_role(migrator_engine, workspace_id=a.workspace_id, user_id=a.user_id, role="viewer")
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2000, 1, 1),
    )
    response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_materialize_endpoint_rejects_unauthenticated_and_demo(
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
    )
    url = f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    assert api_client.post(url).status_code == 401
    assert api_client.post(url, headers={"X-Demo-Token": "a" * 64}).status_code == 401


def test_materialize_endpoint_rejects_foreign_structures_and_workspaces(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2000, 1, 1),
    )
    foreign_id = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{b.structure_id}/materialize"
    )
    foreign_workspace = api_client.post(
        f"/api/v1/workspaces/{b.workspace_id}/fee-structures/{b.structure_id}/materialize"
    )
    forged_body = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize",
        json={
            "workspace_id": str(b.workspace_id),
            "student_id": str(b.student_id),
            "amount_paise": 1,
            "due_date": "1999-01-01",
            "as_of_date": "1999-01-01",
        },
    )
    assert foreign_id.status_code == 404
    assert foreign_id.json()["error"]["code"] == "fee_structure_not_found"
    assert foreign_workspace.status_code == 404
    assert foreign_workspace.json()["error"]["code"] == "workspace_not_found"
    assert forged_body.status_code == 200
    body = forged_body.json()
    assert len(body["inserted_obligations"]) == 2
    assert all(item["amount_paise"] == 450_000 for item in body["inserted_obligations"])
    assert all(item["student_id"] == str(a.student_id) for item in body["inserted_obligations"])


def test_materialize_endpoint_invalid_workspace_timezone(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
    )
    with Session(migrator_engine) as session, session.begin():
        workspace = session.get(Workspace, a.workspace_id)
        assert workspace is not None
        workspace.timezone = "Not/AZone"

    response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "workspace_timezone_invalid"
    assert (
        _obligations_for(
            migrator_engine,
            workspace_id=a.workspace_id,
            fee_structure_id=structure_id,
        )
        == []
    )


def test_materialize_endpoint_audit_failure_rolls_back(
    api_app: FastAPI,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2000, 1, 1),
    )

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr("app.domain.fees.materialization.record_audit_event", fail_audit)
    with TestClient(api_app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
        )
    assert response.status_code == 500
    assert (
        _obligations_for(
            migrator_engine,
            workspace_id=a.workspace_id,
            fee_structure_id=structure_id,
        )
        == []
    )
    assert _materialization_audit(migrator_engine, a.workspace_id) == []


def test_materialize_endpoint_reports_overlap_after_cadence_change(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        cadence="monthly",
        start_date=date(2000, 1, 1),
    )
    url = f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    first = api_client.post(url)
    assert first.status_code == 200
    assert len(first.json()["inserted_obligations"]) == 2

    assert (
        api_client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
            json={"cadence": "quarterly"},
        ).status_code
        == 200
    )
    second = api_client.post(url)
    assert second.status_code == 200
    body = second.json()
    assert body["inserted_obligations"] == []
    assert body["summary"]["inserted"] == 0
    # The two monthly periods can overlap one or both of the current/next
    # quarter candidates depending on today's date, but all of them must be
    # reported as conflicts and none may be inserted.
    assert 1 <= body["summary"]["overlapping"] <= 2
    assert body["summary"]["overlapping"] == len(body["overlapping_periods"])
    assert all(overlap["status"] == "overlap_existing" for overlap in body["overlapping_periods"])
    conflicting_ids = {
        item["id"]
        for overlap in body["overlapping_periods"]
        for item in overlap["conflicting_obligations"]
    }
    assert conflicting_ids == {item["id"] for item in first.json()["inserted_obligations"]}


def test_materialization_audit_contains_no_student_pii(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    phone = "+91 95555 44444"
    email = "materialization.private@example.test"
    guardians = "Materialization Guardian"
    notes = "Materialization private note"
    with Session(migrator_engine) as session, session.begin():
        student = session.get(Student, a.student_id)
        assert student is not None
        student.contact_phone = phone
        student.contact_email = email
        student.guardian_name = guardians
        student.notes = notes
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 1),
    )
    _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    audit = _materialization_audit(migrator_engine, a.workspace_id)
    assert len(audit) == 2
    serialized = json.dumps(
        [
            {
                "before": event.before_state,
                "after": event.after_state,
                "metadata": event.metadata_json,
            }
            for event in audit
        ],
        default=str,
    )
    for sensitive in (phone, email, guardians, notes, "Materialization"):
        assert sensitive not in serialized


def test_materialize_reports_partial_start_without_audit(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 10),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert [(item.period_start, item.period_end) for item in result.inserted] == [
        (date(2026, 2, 1), date(2026, 2, 28))
    ]
    assert [
        (item.period_start, item.period_end, item.reason) for item in result.partial_periods
    ] == [(date(2026, 1, 1), date(2026, 1, 31), "partial_start")]
    assert len(_materialization_audit(migrator_engine, a.workspace_id)) == 1


def test_materialize_reports_partial_end_without_audit(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2025, 12, 1),
        end_date=date(2026, 3, 15),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 3, 1, 12, tzinfo=UTC),
    )
    assert result.inserted == []
    assert [
        (item.period_start, item.period_end, item.reason) for item in result.partial_periods
    ] == [(date(2026, 3, 1), date(2026, 3, 31), "partial_end")]
    assert _materialization_audit(migrator_engine, a.workspace_id) == []


def test_materialize_reports_partial_start_and_end_without_audit(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2026, 1, 10),
        end_date=date(2026, 1, 20),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 1, 15, 12, tzinfo=UTC),
    )
    assert result.inserted == []
    assert [
        (item.period_start, item.period_end, item.reason) for item in result.partial_periods
    ] == [(date(2026, 1, 1), date(2026, 1, 31), "partial_start_and_end")]
    assert _materialization_audit(migrator_engine, a.workspace_id) == []


def test_materialize_endpoint_reports_partial_start(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    month_start = today.replace(day=1)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=month_start.fromordinal(month_start.toordinal() + 1),
    )
    response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["partial_periods"]) == 1
    assert body["partial_periods"][0]["status"] == "partial_period"
    assert body["partial_periods"][0]["reason"] == "partial_start"
    assert body["partial_periods"][0]["period_start"] == month_start.isoformat()
    assert len(body["inserted_obligations"]) == 1
    assert body["inserted_obligations"][0]["period_start"] > month_start.isoformat()


def test_materialize_endpoint_reports_partial_end(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    month_start = today.replace(day=1)
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2000, 1, 1),
        end_date=month_start,
    )
    response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/materialize"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["inserted_obligations"] == []
    assert len(body["partial_periods"]) == 1
    assert body["partial_periods"][0]["status"] == "partial_period"
    assert body["partial_periods"][0]["reason"] == "partial_end"
    assert body["partial_periods"][0]["period_start"] == month_start.isoformat()


def test_activation_records_explicit_database_clock_timestamp(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2025, 1, 1),
    )
    fixed = datetime(2026, 2, 20, 5, tzinfo=UTC)
    monkeypatch.setattr(
        "app.domain.fees.service._database_clock_timestamp",
        lambda _session: fixed,
    )
    with Session(app_engine) as session, session.begin():
        set_user_context(session, a.user_id)
        set_workspace_context(session, a.workspace_id)
        deactivate_fee_structure(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            fee_structure_id=structure_id,
        )
        activate_fee_structure(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            fee_structure_id=structure_id,
        )
    with Session(migrator_engine) as session:
        event = session.scalar(
            select(AuditEvent)
            .where(
                AuditEvent.workspace_id == a.workspace_id,
                AuditEvent.entity_type == "fee_structure",
                AuditEvent.entity_id == structure_id,
                AuditEvent.action == "fee_structure.activated",
            )
            .order_by(AuditEvent.sequence.desc())
            .limit(1)
        )
    assert event is not None
    assert event.created_at == fixed


def test_latest_activation_uses_sequence_not_timestamp(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    structure_id = _create_structure(
        migrator_engine,
        workspace_id=a.workspace_id,
        student_id=a.student_id,
        start_date=date(2025, 1, 1),
    )
    _insert_activation_event(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        fee_structure_id=structure_id,
        created_at=datetime(2026, 2, 20, 5, tzinfo=UTC),
    )
    _insert_activation_event(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        fee_structure_id=structure_id,
        created_at=datetime(2026, 1, 20, 5, tzinfo=UTC),
    )
    result = _materialize(
        app_engine,
        a,
        structure_id,
        now=datetime(2026, 2, 25, 12, tzinfo=UTC),
    )
    assert [(item.period_start, item.period_end) for item in result.inserted] == [
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 31)),
    ]
