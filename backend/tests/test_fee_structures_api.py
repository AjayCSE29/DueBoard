from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.types import AuthenticatedUser
from app.core.config import Settings
from app.db.context import set_user_context, set_workspace_context
from app.domain.audit.models import AuditEvent
from app.domain.enums import FeeCadence
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.fees.service import activate_fee_structure, deactivate_fee_structure
from app.domain.identity.models import WorkspaceMember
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


def _payload(student_id: uuid.UUID, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "student_id": str(student_id),
        "amount_paise": 150_000,
        "cadence": "monthly",
        "due_day": 5,
        "start_date": "2026-01-01",
    }
    payload.update(overrides)
    return payload


def _create_fee_structure(
    client: TestClient,
    workspace_id: uuid.UUID,
    **overrides: object,
) -> dict[str, object]:
    student_id = overrides.pop("student_id", None)
    if student_id is None:
        raise AssertionError("student_id is required")
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/fee-structures",
        json=_payload(uuid.UUID(str(student_id)), **overrides),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _audit_events(engine: Engine, workspace_id: uuid.UUID) -> list[AuditEvent]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(AuditEvent)
                .where(AuditEvent.workspace_id == workspace_id)
                .order_by(AuditEvent.sequence)
            ).all()
        )


def _audit_count(engine: Engine, workspace_id: uuid.UUID) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.workspace_id == workspace_id)
            )
            or 0
        )


def _fee_structure_audit(engine: Engine, workspace_id: uuid.UUID) -> list[AuditEvent]:
    return [
        event
        for event in _audit_events(engine, workspace_id)
        if event.action.startswith("fee_structure.")
    ]


def _run_lockstep_transitions(
    engine: Engine,
    seed: TenantSeed,
    first_operation: Callable[[Session], str],
    second_operation: Callable[[Session], str],
) -> tuple[str, str]:
    results: dict[str, str] = {}
    errors: list[BaseException] = []
    first_ready = threading.Event()
    second_started = threading.Event()

    def configure(session: Session) -> None:
        set_user_context(session, seed.user_id)
        set_workspace_context(session, seed.workspace_id)

    def run_first() -> None:
        try:
            with Session(engine, expire_on_commit=False) as session, session.begin():
                configure(session)
                results["first"] = first_operation(session)
                first_ready.set()
                if not second_started.wait(timeout=10):
                    raise RuntimeError("Second transaction did not start.")
                time.sleep(0.2)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
            first_ready.set()

    def run_second() -> None:
        try:
            if not first_ready.wait(timeout=10):
                raise RuntimeError("First transaction did not acquire the row lock.")
            second_started.set()
            with Session(engine, expire_on_commit=False) as session, session.begin():
                configure(session)
                results["second"] = second_operation(session)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first_thread = threading.Thread(target=run_first)
    second_thread = threading.Thread(target=run_second)
    first_thread.start()
    second_thread.start()
    first_thread.join(timeout=15)
    second_thread.join(timeout=15)
    assert not first_thread.is_alive()
    assert not second_thread.is_alive()
    if errors:
        raise errors[0]
    assert set(results) == {"first", "second"}
    return results["first"], results["second"]


@contextmanager
def _fee_rls_connection(
    engine: Engine,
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


def test_create_cadences_and_list_by_workspace_and_student(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    monthly = _create_fee_structure(api_client, a.workspace_id, student_id=a.student_id)
    quarterly = _create_fee_structure(
        api_client,
        a.workspace_id,
        student_id=a.student_id,
        amount_paise=450_000,
        cadence="quarterly",
        due_day=10,
        start_date="2026-02-01",
        end_date="2026-12-31",
    )
    custom = _create_fee_structure(
        api_client,
        a.workspace_id,
        student_id=a.student_id,
        amount_paise=75_000,
        cadence="custom",
        due_day=28,
        start_date="2026-03-01",
    )

    assert monthly["cadence"] == "monthly"
    assert monthly["is_active"] is True
    assert monthly["workspace_id"] == str(a.workspace_id)
    assert monthly["end_date"] is None
    assert quarterly["cadence"] == "quarterly"
    assert quarterly["end_date"] == "2026-12-31"
    assert custom["cadence"] == "custom"

    all_structures = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"status": "all", "page_size": 100},
    )
    assert all_structures.status_code == 200
    body = all_structures.json()
    assert body["total"] == 4
    assert {
        str(a.structure_id),
        monthly["id"],
        quarterly["id"],
        custom["id"],
    } == {item["id"] for item in body["fee_structures"]}

    by_student = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"student_id": str(a.student_id), "status": "all"},
    )
    assert by_student.json()["total"] == 4

    other_student = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        json={"display_name": "Other Student"},
    )
    assert other_student.status_code == 201
    other_id = other_student.json()["id"]
    _create_fee_structure(api_client, a.workspace_id, student_id=other_id)
    by_other = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"student_id": other_id, "status": "all"},
    )
    assert by_other.json()["total"] == 1
    unknown_student = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"student_id": str(uuid.uuid4())},
    )
    assert unknown_student.json()["total"] == 0


def test_list_status_filters_pagination_and_bounds(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    created = [
        _create_fee_structure(
            api_client,
            a.workspace_id,
            student_id=a.student_id,
            amount_paise=100_000 + index,
        )
        for index in range(3)
    ]
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{created[0]['id']}/deactivate"
        ).status_code
        == 200
    )

    default = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/fee-structures")
    inactive = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"status": "inactive"},
    )
    all_structures = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"status": "all"},
    )
    assert default.json()["total"] == 3
    assert created[0]["id"] not in {item["id"] for item in default.json()["fee_structures"]}
    assert inactive.json()["total"] == 1
    assert inactive.json()["fee_structures"][0]["id"] == created[0]["id"]
    assert all_structures.json()["total"] == 4

    first = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"status": "all", "page": 1, "page_size": 2},
    ).json()
    second = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        params={"status": "all", "page": 2, "page_size": 2},
    ).json()
    assert first["total_pages"] == 2
    assert first["page"] == 1
    assert first["page_size"] == 2
    combined = [item["id"] for item in first["fee_structures"]] + [
        item["id"] for item in second["fee_structures"]
    ]
    assert len(combined) == 4
    assert len(set(combined)) == 4

    for params in (
        {"page_size": 101},
        {"page": 0},
        {"page": 10**20, "page_size": 100},
        {"page": 2**63 + 1, "page_size": 1},
        {"status": "unknown"},
        {"student_id": "not-a-uuid"},
    ):
        response = api_client.get(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
            params=params,
        )
        assert response.status_code == 422, params


def test_get_single_and_foreign_workspace_is_safe_404(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    authenticate(api_app, a.user_id)

    own = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}")
    foreign_id = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{b.structure_id}"
    )
    foreign_workspace = api_client.get(
        f"/api/v1/workspaces/{b.workspace_id}/fee-structures/{b.structure_id}"
    )
    missing = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{uuid.uuid4()}")
    delete = api_client.delete(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}"
    )

    assert own.status_code == 200
    assert own.json()["id"] == str(a.structure_id)
    assert own.json()["cadence"] == FeeCadence.MONTHLY.value
    assert foreign_id.status_code == 404
    assert foreign_id.json()["error"]["code"] == "fee_structure_not_found"
    assert foreign_workspace.status_code == 404
    assert foreign_workspace.json()["error"]["code"] == "workspace_not_found"
    assert delete.status_code == 405
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "fee_structure_not_found"


def test_partial_update_preserves_omitted_clears_end_date_and_rejects_invalid_results(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    created = _create_fee_structure(
        api_client,
        a.workspace_id,
        student_id=a.student_id,
        amount_paise=200_000,
        due_day=7,
        start_date="2026-01-01",
        end_date="2026-06-30",
    )
    structure_id = created["id"]
    with Session(migrator_engine) as session:
        obligation = session.get(FeeObligation, a.obligation_id)
        assert obligation is not None
        obligation_state = (obligation.id, obligation.amount_paise, obligation.updated_at)
    before_audit = _audit_count(migrator_engine, a.workspace_id)

    amount_only = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
        json={"amount_paise": 250_000},
    )
    assert amount_only.status_code == 200
    body = amount_only.json()
    assert body["amount_paise"] == 250_000
    assert body["cadence"] == "monthly"
    assert body["due_day"] == 7
    assert body["start_date"] == "2026-01-01"
    assert body["end_date"] == "2026-06-30"
    assert _audit_count(migrator_engine, a.workspace_id) == before_audit + 1

    same_amount = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
        json={"amount_paise": 250_000},
    )
    assert same_amount.status_code == 200
    assert _audit_count(migrator_engine, a.workspace_id) == before_audit + 1

    resulting_range = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
        json={"start_date": "2026-07-01"},
    )
    assert resulting_range.status_code == 422
    assert resulting_range.json()["error"]["code"] == "validation_error"

    cleared = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
        json={
            "cadence": "quarterly",
            "due_day": 12,
            "start_date": "2026-02-01",
            "end_date": None,
        },
    )
    assert cleared.status_code == 200
    cleared_body = cleared.json()
    assert cleared_body["cadence"] == "quarterly"
    assert cleared_body["due_day"] == 12
    assert cleared_body["start_date"] == "2026-02-01"
    assert cleared_body["end_date"] is None

    invalid_range = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
        json={"start_date": "2026-03-01", "end_date": "2026-02-01"},
    )
    assert invalid_range.status_code == 422

    with Session(migrator_engine) as session:
        stored = session.get(FeeStructure, uuid.UUID(str(structure_id)))
        assert stored is not None
        assert stored.start_date == date(2026, 2, 1)
        assert stored.end_date is None
        obligation_after = session.get(FeeObligation, a.obligation_id)
        assert obligation_after is not None
        assert (
            obligation_after.id,
            obligation_after.amount_paise,
            obligation_after.updated_at,
        ) == (obligation_state)


@pytest.mark.parametrize(
    "updates",
    [
        {},
        {"amount_paise": 250_000},
        {"amount_paise": 0},
        {"amount_paise": -1},
        {"amount_paise": 100.0},
        {"amount_paise": True},
        {"amount_paise": 2**63},
        {"amount_paise": None},
        {"cadence": "weekly"},
        {"cadence": None},
        {"due_day": 0},
        {"due_day": 29},
        {"due_day": 5.0},
        {"due_day": None},
        {"start_date": "2026-02-30"},
        {"start_date": "not-a-date"},
        {"start_date": None},
        {"end_date": "2026-02-30"},
        {"workspace_id": "00000000-0000-0000-0000-000000000001"},
        {"student_id": "00000000-0000-0000-0000-000000000001"},
        {"is_active": False},
        {"unknown_field": "value"},
    ],
    ids=[
        "empty",
        "amount",
        "amount-zero",
        "amount-negative",
        "amount-float",
        "amount-bool",
        "amount-too-large",
        "amount-null",
        "cadence-invalid",
        "cadence-null",
        "due-day-zero",
        "due-day-high",
        "due-day-float",
        "due-day-null",
        "start-invalid-calendar",
        "start-not-iso",
        "start-null",
        "end-invalid",
        "workspace-protected",
        "student-protected",
        "active-protected",
        "unknown",
    ],
)
def test_update_validation_and_noop_suppresses_audit(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    updates: dict[str, object],
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    before = _audit_count(migrator_engine, a.workspace_id)

    response = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}",
        json=updates,
    )

    if updates == {}:
        assert response.status_code == 200
        assert _audit_count(migrator_engine, a.workspace_id) == before
    elif updates == {"amount_paise": 250_000}:
        assert response.status_code == 200
        assert _audit_count(migrator_engine, a.workspace_id) == before + 1
    else:
        assert response.status_code == 422, updates
        assert _audit_count(migrator_engine, a.workspace_id) == before


@pytest.mark.parametrize(
    "overrides",
    [
        {"amount_paise": 0},
        {"amount_paise": -1},
        {"amount_paise": 100.5},
        {"amount_paise": 100.0},
        {"amount_paise": True},
        {"amount_paise": False},
        {"amount_paise": 2**63},
        {"amount_paise": "100"},
        {"cadence": "weekly"},
        {"cadence": "Monthly"},
        {"cadence": None},
        {"due_day": 0},
        {"due_day": 29},
        {"due_day": 1.0},
        {"due_day": True},
        {"start_date": "2026-02-30"},
        {"start_date": "01/02/2026"},
        {"start_date": 20260101},
        {"start_date": None},
        {"end_date": "2025-12-31"},
        {"end_date": "30-01-2026"},
        {"workspace_id": str(uuid.uuid4())},
        {"is_active": False},
        {"unknown_field": "value"},
    ],
    ids=[
        "amount-zero",
        "amount-negative",
        "amount-float",
        "amount-float-integral",
        "amount-bool-true",
        "amount-bool-false",
        "amount-too-large",
        "amount-string",
        "cadence-invalid",
        "cadence-case",
        "cadence-null",
        "due-day-zero",
        "due-day-high",
        "due-day-float",
        "due-day-bool",
        "start-invalid-calendar",
        "start-not-iso",
        "start-integer",
        "start-null",
        "end-before-start",
        "end-not-iso",
        "workspace-protected",
        "active-protected",
        "unknown-field",
    ],
)
def test_create_validation(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    overrides: dict[str, object],
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    before = _audit_count(migrator_engine, a.workspace_id)
    response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        json=_payload(a.student_id, **overrides),
    )
    assert response.status_code == 422, overrides
    assert response.json()["error"]["code"] == "validation_error"
    assert _audit_count(migrator_engine, a.workspace_id) == before


def test_create_requires_same_workspace_student(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    authenticate(api_app, a.user_id)
    before = _audit_count(migrator_engine, a.workspace_id)

    foreign = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        json=_payload(b.student_id),
    )
    missing = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        json=_payload(uuid.uuid4()),
    )
    bad_uuid = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        json={**_payload(a.student_id), "student_id": "not-a-uuid"},
    )

    for response in (foreign, missing):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    assert bad_uuid.status_code == 422
    assert _audit_count(migrator_engine, a.workspace_id) == before
    with Session(migrator_engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(FeeStructure)
                .where(FeeStructure.workspace_id == a.workspace_id)
            )
            == 1
        )


def test_activate_deactivate_idempotent_and_preserve_obligations(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    with Session(migrator_engine) as session:
        obligation = session.get(FeeObligation, a.obligation_id)
        assert obligation is not None
        obligation_state = (obligation.id, obligation.amount_paise, obligation.updated_at)
    before = _audit_count(migrator_engine, a.workspace_id)

    first = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/deactivate"
    )
    assert first.status_code == 200
    assert first.json()["is_active"] is False
    after_first = _audit_count(migrator_engine, a.workspace_id)
    assert after_first == before + 1

    repeated = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/deactivate"
    )
    assert repeated.status_code == 200
    assert repeated.json()["is_active"] is False
    assert _audit_count(migrator_engine, a.workspace_id) == after_first

    activate = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/activate"
    )
    assert activate.status_code == 200
    assert activate.json()["is_active"] is True
    after_activate = _audit_count(migrator_engine, a.workspace_id)
    assert after_activate == after_first + 1

    repeated_activate = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/activate"
    )
    assert repeated_activate.status_code == 200
    assert _audit_count(migrator_engine, a.workspace_id) == after_activate

    with Session(migrator_engine) as session:
        obligation_after = session.get(FeeObligation, a.obligation_id)
        assert obligation_after is not None
        assert (
            obligation_after.id,
            obligation_after.amount_paise,
            obligation_after.updated_at,
        ) == (obligation_state)
    actions = [event.action for event in _fee_structure_audit(migrator_engine, a.workspace_id)]
    assert actions == ["fee_structure.deactivated", "fee_structure.activated"]


@pytest.mark.parametrize("role", ["owner", "admin", "tutor"])
def test_writer_roles_can_manage_fee_structures(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    role: str,
) -> None:
    a = seeded_tenants.a
    _set_role(migrator_engine, workspace_id=a.workspace_id, user_id=a.user_id, role=role)
    authenticate(api_app, a.user_id)

    created = _create_fee_structure(api_client, a.workspace_id, student_id=a.student_id)
    structure_id = created["id"]
    assert (
        api_client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
            json={"amount_paise": 175_000},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/deactivate"
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/activate"
        ).status_code
        == 200
    )


def test_viewer_can_read_but_cannot_mutate(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    _set_role(migrator_engine, workspace_id=a.workspace_id, user_id=a.user_id, role="viewer")
    authenticate(api_app, a.user_id)

    listed = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/fee-structures")
    fetched = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}")
    create = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        json=_payload(a.student_id),
    )
    update = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}",
        json={"amount_paise": 100_000},
    )
    deactivate = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/deactivate"
    )
    activate = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/activate"
    )

    assert listed.status_code == 200
    assert fetched.status_code == 200
    for response in (create, update, deactivate, activate):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


def test_unauthenticated_and_demo_token_requests_are_rejected(
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    base = f"/api/v1/workspaces/{a.workspace_id}/fee-structures"
    assert api_client.get(base).status_code == 401
    assert api_client.post(base, json=_payload(a.student_id)).status_code == 401
    assert api_client.get(base, headers={"X-Demo-Token": "a" * 64}).status_code == 401
    assert (
        api_client.post(
            base,
            json=_payload(a.student_id),
            headers={"X-Demo-Token": "a" * 64},
        ).status_code
        == 401
    )


def test_cross_workspace_access_and_forged_workspace_are_rejected(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    authenticate(api_app, a.user_id)

    list_foreign = api_client.get(f"/api/v1/workspaces/{b.workspace_id}/fee-structures")
    get_foreign_workspace = api_client.get(
        f"/api/v1/workspaces/{b.workspace_id}/fee-structures/{b.structure_id}"
    )
    get_foreign_id = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{b.structure_id}"
    )
    update_foreign = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{b.structure_id}",
        json={"amount_paise": 100_000},
    )
    deactivate_foreign = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{b.structure_id}/deactivate"
    )
    activate_foreign = api_client.post(
        f"/api/v1/workspaces/{b.workspace_id}/fee-structures/{b.structure_id}/activate"
    )
    forged_body = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
        json=_payload(a.student_id, workspace_id=str(b.workspace_id)),
    )

    for response in (
        list_foreign,
        get_foreign_workspace,
        get_foreign_id,
        update_foreign,
        deactivate_foreign,
        activate_foreign,
    ):
        assert response.status_code == 404
    assert get_foreign_id.json()["error"]["code"] == "fee_structure_not_found"
    assert forged_body.status_code == 422


def test_audit_events_cover_mutations_without_student_pii(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    phone = "+91 90000 11111"
    email = "private.fee@example.test"
    guardian = "Private Fee Guardian"
    note = "Private fee note"
    student = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        json={
            "display_name": "Fee PII Student",
            "contact_phone": phone,
            "contact_email": email,
            "guardian_name": guardian,
            "notes": note,
        },
    )
    assert student.status_code == 201
    student_id = student.json()["id"]

    created = _create_fee_structure(
        api_client,
        a.workspace_id,
        student_id=student_id,
        amount_paise=300_000,
        end_date="2026-12-31",
    )
    structure_id = created["id"]
    assert (
        api_client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}",
            json={"amount_paise": 325_000, "cadence": "quarterly"},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/deactivate"
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{structure_id}/activate"
        ).status_code
        == 200
    )

    events = [
        event
        for event in _fee_structure_audit(migrator_engine, a.workspace_id)
        if str(event.entity_id) == structure_id
    ]
    assert [event.action for event in events] == [
        "fee_structure.created",
        "fee_structure.updated",
        "fee_structure.deactivated",
        "fee_structure.activated",
    ]
    assert all(event.actor_user_id == a.user_id for event in events)
    assert all(event.entity_type == "fee_structure" for event in events)
    assert events[0].metadata_json == {
        "fields": ["amount_paise", "cadence", "due_day", "end_date", "start_date"]
    }
    assert events[0].after_state == {
        "amount_paise": 300_000,
        "cadence": "monthly",
        "due_day": 5,
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "is_active": True,
    }
    assert events[1].metadata_json == {"changed_fields": ["amount_paise", "cadence"]}
    assert events[1].before_state == {"amount_paise": 300_000, "cadence": "monthly"}
    assert events[1].after_state == {"amount_paise": 325_000, "cadence": "quarterly"}
    assert events[2].before_state == {"is_active": True}
    assert events[2].after_state == {"is_active": False}
    assert events[3].before_state == {"is_active": False}
    assert events[3].after_state == {"is_active": True}

    serialized = json.dumps(
        [
            {"before": event.before_state, "after": event.after_state, "meta": event.metadata_json}
            for event in events
        ],
        default=str,
    )
    for sensitive in (phone, email, guardian, note):
        assert sensitive not in serialized


def test_audit_failure_rolls_back_fee_structure_mutations(
    api_app: FastAPI,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    inactive_id = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add(
            FeeStructure(
                id=inactive_id,
                workspace_id=a.workspace_id,
                student_id=a.student_id,
                amount_paise=150_000,
                cadence="monthly",
                due_day=5,
                start_date=date(2026, 1, 1),
                end_date=None,
                is_active=False,
            )
        )

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr("app.domain.fees.service.record_audit_event", fail_audit)
    with TestClient(api_app, raise_server_exceptions=False) as client:
        created = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures",
            json=_payload(a.student_id, amount_paise=999_000),
        )
        updated = client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}",
            json={"amount_paise": 999_000},
        )
        deactivated = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{a.structure_id}/deactivate"
        )
        activated = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/fee-structures/{inactive_id}/activate"
        )

    for response in (created, updated, deactivated, activated):
        assert response.status_code == 500
    with Session(migrator_engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(FeeStructure)
                .where(
                    FeeStructure.workspace_id == a.workspace_id,
                    FeeStructure.amount_paise == 999_000,
                )
            )
            == 0
        )
        seeded = session.get(FeeStructure, a.structure_id)
        inactive = session.get(FeeStructure, inactive_id)
        assert seeded is not None and inactive is not None
        assert seeded.amount_paise == 450_000
        assert seeded.is_active is True
        assert inactive.is_active is False


def test_concurrent_activation_creates_one_transition_and_one_audit(
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    integration_settings: Settings,
) -> None:
    a = seeded_tenants.a
    structure_id = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add(
            FeeStructure(
                id=structure_id,
                workspace_id=a.workspace_id,
                student_id=a.student_id,
                amount_paise=150_000,
                cadence="monthly",
                due_day=5,
                start_date=date(2026, 1, 1),
                end_date=None,
                is_active=False,
            )
        )
    before = _audit_count(migrator_engine, a.workspace_id)
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )

    def activate(session: Session) -> str:
        structure = activate_fee_structure(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            fee_structure_id=structure_id,
        )
        return "active" if structure.is_active else "inactive"

    try:
        first, second = _run_lockstep_transitions(engine, a, activate, activate)
    finally:
        engine.dispose()

    assert first == second == "active"
    assert _audit_count(migrator_engine, a.workspace_id) == before + 1
    actions = [event.action for event in _fee_structure_audit(migrator_engine, a.workspace_id)]
    assert actions.count("fee_structure.activated") == 1


def test_concurrent_deactivation_creates_one_transition_and_one_audit(
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    integration_settings: Settings,
) -> None:
    a = seeded_tenants.a
    before = _audit_count(migrator_engine, a.workspace_id)
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )

    def deactivate(session: Session) -> str:
        structure = deactivate_fee_structure(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            fee_structure_id=a.structure_id,
        )
        return "active" if structure.is_active else "inactive"

    try:
        first, second = _run_lockstep_transitions(engine, a, deactivate, deactivate)
    finally:
        engine.dispose()

    assert first == second == "inactive"
    assert _audit_count(migrator_engine, a.workspace_id) == before + 1
    actions = [event.action for event in _fee_structure_audit(migrator_engine, a.workspace_id)]
    assert actions.count("fee_structure.deactivated") == 1


def test_fee_structures_rls_isolates_app_role_connection(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    with _fee_rls_connection(app_engine, a.user_id, a.workspace_id) as connection:
        assert connection.scalar(text("SELECT current_user")) == "dueboard_app"
        assert (
            connection.scalar(
                text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
            is False
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fee_structures WHERE workspace_id = :workspace_id"),
                {"workspace_id": a.workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fee_structures WHERE workspace_id = :workspace_id"),
                {"workspace_id": b.workspace_id},
            )
            == 0
        )
    with _fee_rls_connection(app_engine, a.user_id, None) as connection:
        assert connection.scalar(text("SELECT count(*) FROM fee_structures")) == 0


def test_cross_workspace_student_reference_is_rejected_by_database(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    with app_engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(
                text("SELECT set_config('app.current_user_id', :value, true)"),
                {"value": str(a.user_id)},
            )
            connection.execute(
                text("SELECT set_config('app.current_workspace_id', :value, true)"),
                {"value": str(a.workspace_id)},
            )
            with pytest.raises(IntegrityError):
                connection.execute(
                    text(
                        """
                        INSERT INTO fee_structures (
                            workspace_id, student_id, amount_paise, cadence,
                            due_day, start_date, end_date, is_active
                        ) VALUES (
                            :workspace_id, :student_id, 100000, 'monthly',
                            5, DATE '2026-01-01', NULL, true
                        )
                        """
                    ),
                    {
                        "workspace_id": a.workspace_id,
                        "student_id": b.student_id,
                    },
                )
        finally:
            transaction.rollback()

    with Session(migrator_engine) as session:
        assert session.get(Student, b.student_id) is not None
        assert (
            session.scalar(
                select(func.count())
                .select_from(FeeStructure)
                .where(FeeStructure.workspace_id == a.workspace_id)
            )
            == 1
        )


def test_amount_boundaries_accept_one_paise_and_bigint_max(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)

    one_paise = _create_fee_structure(
        api_client,
        a.workspace_id,
        student_id=a.student_id,
        amount_paise=1,
    )
    max_paise = _create_fee_structure(
        api_client,
        a.workspace_id,
        student_id=a.student_id,
        amount_paise=2**63 - 1,
    )

    assert one_paise["amount_paise"] == 1
    assert max_paise["amount_paise"] == 2**63 - 1
