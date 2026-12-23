from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.config import Settings
from app.core.errors import AppError
from app.db.context import set_user_context, set_workspace_context
from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation
from app.domain.fees.obligation_lifecycle import (
    cancel_fee_obligation,
    waive_fee_obligation,
)
from app.domain.payments.models import PaymentAllocation
from tests.test_fee_obligations_api import (
    _app_role_connection,
    _create_allocation,
    _create_obligation,
    _create_student,
    _create_workspace,
    _set_role,
    _view_rows,
    authenticate,
)


@pytest.fixture
def workspace_factory(
    migrator_engine: Engine,
    delete_workspace: Callable[[object], None],
) -> Iterator[Callable[[uuid.UUID], uuid.UUID]]:
    created: list[uuid.UUID] = []

    def create(user_id: uuid.UUID) -> uuid.UUID:
        workspace_id = _create_workspace(migrator_engine, user_id)
        created.append(workspace_id)
        return workspace_id

    try:
        yield create
    finally:
        for workspace_id in reversed(created):
            delete_workspace(workspace_id)


def _create_active_obligation(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
    period_start: date = date(2026, 1, 1),
    period_end: date = date(2026, 1, 31),
    due_date: date = date(2026, 1, 10),
    amount_paise: int = 450_000,
) -> uuid.UUID:
    return _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=student_id,
        fee_structure_id=None,
        period_start=period_start,
        period_end=period_end,
        due_date=due_date,
        amount_paise=amount_paise,
    )


def _lifecycle_events(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
) -> list[AuditEvent]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.workspace_id == workspace_id,
                    AuditEvent.entity_id == obligation_id,
                    AuditEvent.action.in_(("fee_obligation.waived", "fee_obligation.cancelled")),
                )
                .order_by(AuditEvent.sequence)
            ).all()
        )


def _obligation(engine: Engine, obligation_id: uuid.UUID) -> FeeObligation:
    with Session(engine) as session:
        obligation = session.get(FeeObligation, obligation_id)
        assert obligation is not None
        return obligation


def _allocation_count(engine: Engine, obligation_id: uuid.UUID) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(PaymentAllocation)
                .where(PaymentAllocation.obligation_id == obligation_id)
            )
            or 0
        )


def _reverse_allocation(
    engine: Engine,
    *,
    allocation_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    with Session(engine) as session, session.begin():
        allocation = session.get(PaymentAllocation, allocation_id)
        assert allocation is not None
        allocation.status = "reversed"
        allocation.reversed_at = datetime.now(UTC)
        allocation.reversed_by = user_id
        allocation.reversal_reason = "Synthetic reversal"


def _post(
    client: TestClient,
    target_workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
    action: str,
    **body: object,
) -> object:
    return client.post(
        f"/api/v1/workspaces/{target_workspace_id}/fee-obligations/{obligation_id}/{action}",
        json=body,
    )


def test_waive_active_pending_obligation(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Waiver Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    response = _post(
        api_client,
        workspace_id,
        obligation_id,
        "waive",
        reason="  Medical hardship  ",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lifecycle_status"] == "waived"
    assert body["settlement_status"] == "waived"
    assert body["paid_paise"] == 0
    assert body["outstanding_paise"] == 450_000

    stored = _obligation(migrator_engine, obligation_id)
    assert stored.lifecycle_status == "waived"
    assert stored.waived_reason == "Medical hardship"
    view = _view_rows(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert view[0]["settlement_status"] == "waived"
    assert view[0]["paid_paise"] == 0
    assert view[0]["outstanding_paise"] == 450_000

    events = _lifecycle_events(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert len(events) == 1
    assert events[0].action == "fee_obligation.waived"
    assert events[0].entity_type == "fee_obligation"
    assert events[0].entity_id == obligation_id
    assert events[0].actor_user_id == user_id
    assert events[0].before_state == {"lifecycle_status": "active"}
    assert events[0].after_state == {
        "lifecycle_status": "waived",
        "waived_reason": "Medical hardship",
    }
    assert events[0].metadata_json == {"reason": "Medical hardship"}

    detail = api_client.get(f"/api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}")
    assert detail.status_code == 200
    assert detail.json() == body


def test_waive_partially_paid_preserves_allocations(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Partial Waiver Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    allocation_id = _create_allocation(
        migrator_engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=obligation_id,
        amount_paise=200_000,
        txn_date=date(2026, 1, 12),
    )
    before_allocations = _allocation_count(migrator_engine, obligation_id)
    authenticate(api_app, user_id)

    response = _post(
        api_client,
        workspace_id,
        obligation_id,
        "waive",
        reason="Partial hardship",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["lifecycle_status"] == "waived"
    assert body["settlement_status"] == "waived"
    assert body["paid_paise"] == 200_000
    assert body["outstanding_paise"] == 250_000
    assert _allocation_count(migrator_engine, obligation_id) == before_allocations
    with Session(migrator_engine) as session:
        allocation = session.get(PaymentAllocation, allocation_id)
        assert allocation is not None
        assert allocation.status == "posted"
    view = _view_rows(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert view[0]["paid_paise"] == 200_000
    assert view[0]["outstanding_paise"] == 250_000
    assert view[0]["settlement_status"] == "waived"


def test_waive_fully_paid_obligation_is_rejected(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Paid Waiver Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    _create_allocation(
        migrator_engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=obligation_id,
        amount_paise=450_000,
        txn_date=date(2026, 1, 12),
    )
    authenticate(api_app, user_id)

    response = _post(
        api_client,
        workspace_id,
        obligation_id,
        "waive",
        reason="Should not apply",
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "obligation_fully_paid"
    stored = _obligation(migrator_engine, obligation_id)
    assert stored.lifecycle_status == "active"
    assert stored.waived_reason is None
    assert (
        _lifecycle_events(
            migrator_engine,
            workspace_id=workspace_id,
            obligation_id=obligation_id,
        )
        == []
    )


@pytest.mark.parametrize("action", ["waive", "cancel"])
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"reason": ""},
        {"reason": "   "},
        {"reason": "x" * 1001},
        {"reason": None},
        {"reason": 123},
        {"reason": "Valid", "workspace_id": str(uuid.uuid4())},
    ],
    ids=[
        "missing",
        "empty",
        "whitespace",
        "too-long",
        "null",
        "non-string",
        "extra-field",
    ],
)
def test_lifecycle_reason_validation(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    action: str,
    body: dict[str, object],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Reason Validation Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    response = _post(api_client, workspace_id, obligation_id, action, **body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "active"
    assert (
        _lifecycle_events(
            migrator_engine,
            workspace_id=workspace_id,
            obligation_id=obligation_id,
        )
        == []
    )


def test_repeated_waiver_is_idempotent_and_preserves_reason(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Repeated Waiver Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    first = _post(api_client, workspace_id, obligation_id, "waive", reason="First reason")
    second = _post(api_client, workspace_id, obligation_id, "waive", reason="Second reason")
    assert first.status_code == second.status_code == 200
    stored = _obligation(migrator_engine, obligation_id)
    assert stored.waived_reason == "First reason"
    events = _lifecycle_events(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert len(events) == 1
    assert events[0].metadata_json == {"reason": "First reason"}


def test_cancel_active_obligation_without_allocations(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Cancel Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    response = _post(
        api_client,
        workspace_id,
        obligation_id,
        "cancel",
        reason="  Created in error  ",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["lifecycle_status"] == "cancelled"
    assert body["settlement_status"] == "cancelled"
    assert body["paid_paise"] == 0
    assert body["outstanding_paise"] == 450_000
    stored = _obligation(migrator_engine, obligation_id)
    assert stored.lifecycle_status == "cancelled"
    assert stored.waived_reason is None
    events = _lifecycle_events(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert len(events) == 1
    assert events[0].action == "fee_obligation.cancelled"
    assert events[0].after_state == {"lifecycle_status": "cancelled"}
    assert events[0].metadata_json == {"reason": "Created in error"}


def test_cancel_with_posted_allocation_is_rejected(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Cancel Blocked Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    _create_allocation(
        migrator_engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=obligation_id,
        amount_paise=200_000,
        txn_date=date(2026, 1, 12),
    )
    authenticate(api_app, user_id)

    response = _post(api_client, workspace_id, obligation_id, "cancel", reason="Should not apply")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "obligation_has_posted_allocations"
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "active"
    assert (
        _lifecycle_events(
            migrator_engine,
            workspace_id=workspace_id,
            obligation_id=obligation_id,
        )
        == []
    )
    assert _allocation_count(migrator_engine, obligation_id) == 1


def test_reversed_allocation_does_not_block_cancellation(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Reversed Allocation Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    allocation_id = _create_allocation(
        migrator_engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=obligation_id,
        amount_paise=200_000,
        txn_date=date(2026, 1, 12),
    )
    _reverse_allocation(
        migrator_engine,
        allocation_id=allocation_id,
        user_id=user_id,
    )
    authenticate(api_app, user_id)

    response = _post(
        api_client,
        workspace_id,
        obligation_id,
        "cancel",
        reason="No posted payments remain",
    )
    assert response.status_code == 200
    assert response.json()["lifecycle_status"] == "cancelled"
    assert response.json()["settlement_status"] == "cancelled"
    assert response.json()["paid_paise"] == 0
    with Session(migrator_engine) as session:
        allocation = session.get(PaymentAllocation, allocation_id)
        assert allocation is not None
        assert allocation.status == "reversed"
        assert allocation.reversal_reason == "Synthetic reversal"
    assert _allocation_count(migrator_engine, obligation_id) == 1


def test_waive_after_cancel_is_conflict(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Cancel Then Waive Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    assert (
        _post(api_client, workspace_id, obligation_id, "cancel", reason="Cancel first").status_code
        == 200
    )

    response = _post(api_client, workspace_id, obligation_id, "waive", reason="Then waive")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_lifecycle_transition"
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "cancelled"
    assert (
        len(
            _lifecycle_events(
                migrator_engine,
                workspace_id=workspace_id,
                obligation_id=obligation_id,
            )
        )
        == 1
    )


def test_cancel_after_waive_is_conflict(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Waive Then Cancel Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    assert (
        _post(api_client, workspace_id, obligation_id, "waive", reason="Waive first").status_code
        == 200
    )

    response = _post(api_client, workspace_id, obligation_id, "cancel", reason="Then cancel")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_lifecycle_transition"
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "waived"
    assert (
        len(
            _lifecycle_events(
                migrator_engine,
                workspace_id=workspace_id,
                obligation_id=obligation_id,
            )
        )
        == 1
    )


def test_repeated_cancellation_is_idempotent_and_preserves_audit_reason(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Repeated Cancel Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    first = _post(api_client, workspace_id, obligation_id, "cancel", reason="First cancel")
    second = _post(api_client, workspace_id, obligation_id, "cancel", reason="Second cancel")
    assert first.status_code == second.status_code == 200
    events = _lifecycle_events(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert len(events) == 1
    assert events[0].metadata_json == {"reason": "First cancel"}
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "cancelled"


def test_concurrent_opposite_transitions_cannot_both_succeed(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Concurrent Lifecycle Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    barrier = threading.Barrier(2)
    results: dict[str, str] = {}
    errors: list[BaseException] = []

    def run(key: str, operation: Callable[[Session], object]) -> None:
        try:
            barrier.wait(timeout=10)
            with Session(engine) as session, session.begin():
                set_user_context(session, user_id)
                set_workspace_context(session, workspace_id)
                operation(session)
            results[key] = "ok"
        except AppError as exc:
            results[key] = f"error:{exc.status_code}:{exc.code}"
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    def waive(session: Session) -> object:
        return waive_fee_obligation(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            reason="Concurrent waiver",
        )

    def cancel(session: Session) -> object:
        return cancel_fee_obligation(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            reason="Concurrent cancellation",
        )

    first = threading.Thread(target=run, args=("waive", waive))
    second = threading.Thread(target=run, args=("cancel", cancel))
    try:
        first.start()
        second.start()
        first.join(timeout=15)
        second.join(timeout=15)
    finally:
        engine.dispose()

    assert not first.is_alive()
    assert not second.is_alive()
    if errors:
        raise errors[0]
    assert sorted(results.values()) == [
        "error:409:invalid_lifecycle_transition",
        "ok",
    ]
    stored = _obligation(migrator_engine, obligation_id)
    assert stored.lifecycle_status in {"waived", "cancelled"}
    events = _lifecycle_events(
        migrator_engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert len(events) == 1
    assert events[0].action == (
        "fee_obligation.waived"
        if stored.lifecycle_status == "waived"
        else "fee_obligation.cancelled"
    )


def test_concurrent_waivers_create_one_audit(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Concurrent Waiver Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    barrier = threading.Barrier(2)
    results: list[str] = []
    errors: list[BaseException] = []

    def run() -> None:
        try:
            barrier.wait(timeout=10)
            with Session(engine) as session, session.begin():
                set_user_context(session, user_id)
                set_workspace_context(session, workspace_id)
                waive_fee_obligation(
                    session,
                    workspace_id=workspace_id,
                    actor=AuthenticatedUser(user_id=user_id),
                    actor_role="owner",
                    obligation_id=obligation_id,
                    reason="Concurrent waiver",
                )
            results.append("ok")
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first = threading.Thread(target=run)
    second = threading.Thread(target=run)
    try:
        first.start()
        second.start()
        first.join(timeout=15)
        second.join(timeout=15)
    finally:
        engine.dispose()

    assert not first.is_alive()
    assert not second.is_alive()
    if errors:
        raise errors[0]
    assert results == ["ok", "ok"]
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "waived"
    assert (
        len(
            _lifecycle_events(
                migrator_engine,
                workspace_id=workspace_id,
                obligation_id=obligation_id,
            )
        )
        == 1
    )


def test_no_reactivation_transition_is_exposed(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="No Reactivation Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    assert (
        _post(api_client, workspace_id, obligation_id, "waive", reason="Terminal").status_code
        == 200
    )

    response = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}/activate"
    )
    assert response.status_code in {404, 405}
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "waived"


def test_audit_failure_rolls_back_waiver_and_cancellation(
    api_app: FastAPI,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Rollback Lifecycle Student",
    )
    waiver_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
    )
    cancellation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        due_date=date(2026, 2, 10),
    )
    authenticate(api_app, user_id)

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr("app.domain.fees.obligation_lifecycle.record_audit_event", fail_audit)
    with TestClient(api_app, raise_server_exceptions=False) as client:
        waived = _post(client, workspace_id, waiver_id, "waive", reason="Should roll back")
        cancelled = _post(
            client, workspace_id, cancellation_id, "cancel", reason="Should roll back"
        )
    assert waived.status_code == 500
    assert cancelled.status_code == 500
    assert _obligation(migrator_engine, waiver_id).lifecycle_status == "active"
    assert _obligation(migrator_engine, waiver_id).waived_reason is None
    assert _obligation(migrator_engine, cancellation_id).lifecycle_status == "active"
    assert (
        _lifecycle_events(
            migrator_engine,
            workspace_id=workspace_id,
            obligation_id=waiver_id,
        )
        == []
    )
    assert (
        _lifecycle_events(
            migrator_engine,
            workspace_id=workspace_id,
            obligation_id=cancellation_id,
        )
        == []
    )


@pytest.mark.parametrize("role", ["owner", "admin", "tutor"])
def test_writer_roles_can_waive_and_cancel(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    role: str,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    _set_role(
        migrator_engine,
        workspace_id=workspace_id,
        user_id=user_id,
        role=role,
    )
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name=f"{role} Lifecycle Student",
    )
    waiver_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
    )
    cancellation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        due_date=date(2026, 2, 10),
    )
    authenticate(api_app, user_id)

    assert (
        _post(api_client, workspace_id, waiver_id, "waive", reason="Role waiver").status_code == 200
    )
    assert (
        _post(
            api_client,
            workspace_id,
            cancellation_id,
            "cancel",
            reason="Role cancellation",
        ).status_code
        == 200
    )


def test_viewer_cannot_change_obligation_lifecycle(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    _set_role(
        migrator_engine,
        workspace_id=workspace_id,
        user_id=user_id,
        role="viewer",
    )
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Viewer Lifecycle Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    for action in ("waive", "cancel"):
        response = _post(api_client, workspace_id, obligation_id, action, reason="Forbidden")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


def test_unauthenticated_and_demo_token_are_rejected(
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Unauthenticated Lifecycle Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    url = f"/api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}/waive"
    assert api_client.post(url, json={"reason": "x"}).status_code == 401
    assert (
        api_client.post(
            url,
            json={"reason": "x"},
            headers={"X-Demo-Token": "a" * 64},
        ).status_code
        == 401
    )


def test_foreign_workspace_and_obligation_ids_are_denied(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    other_user_id = uuid.uuid4()
    other_workspace_id = workspace_factory(other_user_id)
    own_student = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Own Lifecycle Student",
    )
    other_student = _create_student(
        migrator_engine,
        workspace_id=other_workspace_id,
        display_name="Other Lifecycle Student",
    )
    own_obligation = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=own_student,
    )
    other_obligation = _create_active_obligation(
        migrator_engine,
        workspace_id=other_workspace_id,
        student_id=other_student,
    )
    authenticate(api_app, user_id)

    foreign_id = _post(
        api_client,
        workspace_id,
        other_obligation,
        "waive",
        reason="Foreign ID",
    )
    foreign_workspace = _post(
        api_client,
        other_workspace_id,
        other_obligation,
        "waive",
        reason="Foreign workspace",
    )
    forged_body = _post(
        api_client,
        workspace_id,
        own_obligation,
        "waive",
        reason="Own obligation",
        workspace_id=str(other_workspace_id),
    )
    assert foreign_id.status_code == 404
    assert foreign_id.json()["error"]["code"] == "fee_obligation_not_found"
    assert foreign_workspace.status_code == 404
    assert foreign_workspace.json()["error"]["code"] == "workspace_not_found"
    assert forged_body.status_code == 422
    assert _obligation(migrator_engine, own_obligation).lifecycle_status == "active"
    assert _obligation(migrator_engine, other_obligation).lifecycle_status == "active"


def test_lifecycle_rls_isolates_app_role(
    migrator_engine: Engine,
    app_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    other_user_id = uuid.uuid4()
    other_workspace_id = workspace_factory(other_user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="RLS Lifecycle Student",
    )
    _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    other_student = _create_student(
        migrator_engine,
        workspace_id=other_workspace_id,
        display_name="Other RLS Lifecycle Student",
    )
    _create_active_obligation(
        migrator_engine,
        workspace_id=other_workspace_id,
        student_id=other_student,
    )

    with _app_role_connection(
        app_engine,
        user_id=user_id,
        workspace_id=workspace_id,
    ) as connection:
        assert connection.scalar(text("SELECT current_user")) == "dueboard_app"
        assert (
            connection.scalar(
                text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
            is False
        )
        assert (
            connection.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"))
            is False
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fee_obligations WHERE workspace_id = :workspace_id"),
                {"workspace_id": workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fee_obligations WHERE workspace_id = :workspace_id"),
                {"workspace_id": other_workspace_id},
            )
            == 0
        )
    with _app_role_connection(
        app_engine,
        user_id=user_id,
        workspace_id=None,
    ) as connection:
        assert connection.scalar(text("SELECT count(*) FROM fee_obligations")) == 0
