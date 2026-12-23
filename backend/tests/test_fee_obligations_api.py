from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.types import AuthenticatedUser
from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.imports.models import ImportedTransaction
from app.domain.payments.models import PaymentAllocation
from app.domain.students.models import Student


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


def _create_workspace(engine: Engine, user_id: uuid.UUID) -> uuid.UUID:
    with Session(engine) as session, session.begin():
        workspace = Workspace(
            name=f"Ledger Workspace {uuid.uuid4()}",
            timezone="Asia/Kolkata",
            currency="INR",
            is_demo=False,
            demo_seed_version=None,
            created_by=user_id,
        )
        session.add(workspace)
        session.flush()
        session.add(
            WorkspaceMember(
                workspace_id=workspace.id,
                user_id=user_id,
                role="owner",
            )
        )
        return workspace.id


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


def _create_student(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    display_name: str,
    status: str = "active",
) -> uuid.UUID:
    with Session(engine) as session, session.begin():
        student = Student(
            workspace_id=workspace_id,
            display_name=display_name,
            status=status,
            archived_at=datetime.now(UTC) if status == "archived" else None,
        )
        session.add(student)
        session.flush()
        return student.id


def _create_structure(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
    amount_paise: int = 450_000,
    cadence: str = "monthly",
    due_day: int = 5,
    start_date: date = date(2026, 1, 1),
) -> uuid.UUID:
    with Session(engine) as session, session.begin():
        structure = FeeStructure(
            workspace_id=workspace_id,
            student_id=student_id,
            amount_paise=amount_paise,
            cadence=cadence,
            due_day=due_day,
            start_date=start_date,
            end_date=None,
            is_active=True,
        )
        session.add(structure)
        session.flush()
        return structure.id


def _create_obligation(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
    fee_structure_id: uuid.UUID | None,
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


def _create_allocation(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    obligation_id: uuid.UUID,
    amount_paise: int,
    txn_date: date,
) -> uuid.UUID:
    with Session(engine) as session, session.begin():
        transaction = ImportedTransaction(
            workspace_id=workspace_id,
            origin="manual",
            import_id=None,
            source_row_number=None,
            txn_date=txn_date,
            amount_paise=amount_paise,
            direction="credit",
            reference=f"MANUAL-{uuid.uuid4()}",
            description_raw="Synthetic manual allocation",
            description_normalized="synthetic manual allocation",
            dedupe_fingerprint=None,
            duplicate_of_transaction_id=None,
            created_by=user_id,
            status="confirmed",
        )
        session.add(transaction)
        session.flush()
        allocation = PaymentAllocation(
            workspace_id=workspace_id,
            transaction_id=transaction.id,
            obligation_id=obligation_id,
            amount_paise=amount_paise,
            confirmed_by=user_id,
            confirmed_at=datetime.now(UTC),
            status="posted",
        )
        session.add(allocation)
        session.flush()
        return allocation.id


def _seed_ledger(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, uuid.UUID]:
    active_student = _create_student(
        engine,
        workspace_id=workspace_id,
        display_name="Active Ledger Student",
    )
    archived_student = _create_student(
        engine,
        workspace_id=workspace_id,
        display_name="Archived Ledger Student",
        status="archived",
    )
    structure_id = _create_structure(
        engine,
        workspace_id=workspace_id,
        student_id=active_student,
    )
    archived_structure_id = _create_structure(
        engine,
        workspace_id=workspace_id,
        student_id=archived_student,
        amount_paise=300_000,
        start_date=date(2025, 1, 1),
    )
    pending = _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=active_student,
        fee_structure_id=structure_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        due_date=date(2026, 1, 10),
    )
    partially_paid = _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=active_student,
        fee_structure_id=structure_id,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        due_date=date(2026, 2, 10),
    )
    paid = _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=active_student,
        fee_structure_id=structure_id,
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        due_date=date(2026, 3, 10),
    )
    waived = _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=active_student,
        fee_structure_id=None,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        due_date=date(2026, 4, 10),
        lifecycle_status="waived",
        waived_reason="Synthetic waiver",
    )
    cancelled = _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=active_student,
        fee_structure_id=None,
        period_start=date(2026, 5, 1),
        period_end=date(2026, 5, 31),
        due_date=date(2026, 5, 10),
        lifecycle_status="cancelled",
    )
    archived_student_obligation = _create_obligation(
        engine,
        workspace_id=workspace_id,
        student_id=archived_student,
        fee_structure_id=archived_structure_id,
        period_start=date(2026, 6, 1),
        period_end=date(2026, 6, 30),
        due_date=date(2026, 6, 10),
        amount_paise=300_000,
    )
    _create_allocation(
        engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=partially_paid,
        amount_paise=200_000,
        txn_date=date(2026, 2, 12),
    )
    _create_allocation(
        engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=paid,
        amount_paise=200_000,
        txn_date=date(2026, 3, 12),
    )
    _create_allocation(
        engine,
        workspace_id=workspace_id,
        user_id=user_id,
        obligation_id=paid,
        amount_paise=250_000,
        txn_date=date(2026, 3, 13),
    )
    return {
        "active_student": active_student,
        "archived_student": archived_student,
        "structure_id": structure_id,
        "archived_structure_id": archived_structure_id,
        "pending": pending,
        "partially_paid": partially_paid,
        "paid": paid,
        "waived": waived,
        "cancelled": cancelled,
        "archived_student_obligation": archived_student_obligation,
    }


def _view_rows(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID | None = None,
) -> list[dict[str, object]]:
    query = (
        "SELECT obligation_id, paid_paise, outstanding_paise, settlement_status "
        "FROM fee_obligation_balances WHERE workspace_id = :workspace_id"
    )
    params: dict[str, object] = {"workspace_id": workspace_id}
    if obligation_id is not None:
        query += " AND obligation_id = :obligation_id"
        params["obligation_id"] = obligation_id
    query += " ORDER BY due_date, period_start, obligation_id"
    with Session(engine) as session:
        return [dict(row) for row in session.execute(text(query), params).mappings().all()]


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


def test_empty_workspace_returns_zero(
    api_app: FastAPI,
    api_client: TestClient,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    authenticate(api_app, user_id)

    response = api_client.get(f"/api/v1/workspaces/{workspace_id}/fee-obligations")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "obligations": [],
        "total": 0,
        "page": 1,
        "page_size": 25,
        "total_pages": 0,
    }


def test_list_and_detail_use_authoritative_view_values(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    ids = _seed_ledger(migrator_engine, workspace_id=workspace_id, user_id=user_id)
    authenticate(api_app, user_id)
    before_audit = _audit_count(migrator_engine, workspace_id)
    with Session(migrator_engine) as session:
        before_states = {
            obligation.id: (
                obligation.lifecycle_status,
                obligation.amount_paise,
                obligation.updated_at,
            )
            for obligation in session.scalars(
                select(FeeObligation).where(FeeObligation.workspace_id == workspace_id)
            ).all()
        }

    response = api_client.get(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations",
        params={"page_size": 100},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 6
    assert body["page"] == 1
    assert body["page_size"] == 100
    assert body["total_pages"] == 1
    by_id = {item["id"]: item for item in body["obligations"]}
    assert set(by_id) == {
        str(ids[key])
        for key in (
            "pending",
            "partially_paid",
            "paid",
            "waived",
            "cancelled",
            "archived_student_obligation",
        )
    }
    for item in by_id.values():
        assert set(item) == {
            "id",
            "workspace_id",
            "student_id",
            "student_name",
            "student_status",
            "fee_structure_id",
            "period_start",
            "period_end",
            "due_date",
            "amount_paise",
            "lifecycle_status",
            "paid_paise",
            "outstanding_paise",
            "settlement_status",
        }

    expected = {
        str(ids["pending"]): ("pending", 0, 450_000),
        str(ids["partially_paid"]): ("partially_paid", 200_000, 250_000),
        str(ids["paid"]): ("paid", 450_000, 0),
        str(ids["waived"]): ("waived", 0, 450_000),
        str(ids["cancelled"]): ("cancelled", 0, 450_000),
        str(ids["archived_student_obligation"]): ("pending", 0, 300_000),
    }
    for obligation_id, (status, paid, outstanding) in expected.items():
        item = by_id[obligation_id]
        assert item["settlement_status"] == status
        assert item["paid_paise"] == paid
        assert item["outstanding_paise"] == outstanding
        expected_amount = (
            300_000 if obligation_id == str(ids["archived_student_obligation"]) else 450_000
        )
        assert item["amount_paise"] == expected_amount
    assert by_id[str(ids["pending"])]["fee_structure_id"] == str(ids["structure_id"])
    assert by_id[str(ids["waived"])]["fee_structure_id"] is None
    assert by_id[str(ids["archived_student_obligation"])]["student_status"] == "archived"
    assert by_id[str(ids["archived_student_obligation"])]["student_name"] == (
        "Archived Ledger Student"
    )

    view_rows = _view_rows(migrator_engine, workspace_id=workspace_id)
    view_by_id = {str(row["obligation_id"]): row for row in view_rows}
    for obligation_id, (status, paid, outstanding) in expected.items():
        assert view_by_id[obligation_id]["settlement_status"] == status
        assert view_by_id[obligation_id]["paid_paise"] == paid
        assert view_by_id[obligation_id]["outstanding_paise"] == outstanding

    detail = api_client.get(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations/{ids['partially_paid']}"
    )
    assert detail.status_code == 200
    assert detail.json() == by_id[str(ids["partially_paid"])]

    assert _audit_count(migrator_engine, workspace_id) == before_audit
    with Session(migrator_engine) as session:
        after_states = {
            obligation.id: (
                obligation.lifecycle_status,
                obligation.amount_paise,
                obligation.updated_at,
            )
            for obligation in session.scalars(
                select(FeeObligation).where(FeeObligation.workspace_id == workspace_id)
            ).all()
        }
    assert after_states == before_states


def test_filters_due_boundaries_and_invalid_values(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    ids = _seed_ledger(migrator_engine, workspace_id=workspace_id, user_id=user_id)
    authenticate(api_app, user_id)
    base = f"/api/v1/workspaces/{workspace_id}/fee-obligations"

    def ids_for(**params: object) -> set[str]:
        response = api_client.get(base, params=params)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["obligations"]}

    assert ids_for(lifecycle_status="active") == {
        str(ids["pending"]),
        str(ids["partially_paid"]),
        str(ids["paid"]),
        str(ids["archived_student_obligation"]),
    }
    assert ids_for(lifecycle_status="waived") == {str(ids["waived"])}
    assert ids_for(lifecycle_status="cancelled") == {str(ids["cancelled"])}
    assert ids_for(settlement_status="pending") == {
        str(ids["pending"]),
        str(ids["archived_student_obligation"]),
    }
    assert ids_for(settlement_status="partially_paid") == {str(ids["partially_paid"])}
    assert ids_for(settlement_status="paid") == {str(ids["paid"])}
    assert ids_for(settlement_status="waived") == {str(ids["waived"])}
    assert ids_for(settlement_status="cancelled") == {str(ids["cancelled"])}
    assert ids_for(student_status="active") == {
        str(ids["pending"]),
        str(ids["partially_paid"]),
        str(ids["paid"]),
        str(ids["waived"]),
        str(ids["cancelled"]),
    }
    assert ids_for(student_status="archived") == {str(ids["archived_student_obligation"])}
    assert ids_for(student_id=str(ids["active_student"])) == {
        str(ids["pending"]),
        str(ids["partially_paid"]),
        str(ids["paid"]),
        str(ids["waived"]),
        str(ids["cancelled"]),
    }
    assert ids_for(due_from="2026-02-10", due_to="2026-04-10") == {
        str(ids["partially_paid"]),
        str(ids["paid"]),
        str(ids["waived"]),
    }

    for params in (
        {"lifecycle_status": "unknown"},
        {"settlement_status": "unknown"},
        {"student_status": "unknown"},
        {"student_id": "not-a-uuid"},
        {"due_from": "not-a-date"},
        {"due_to": "2026-13-01"},
        {"due_from": "2026-05-01", "due_to": "2026-04-01"},
        {"page": 0},
        {"page_size": 101},
        {"page": 10**20, "page_size": 100},
        {"page": 2**63 + 1, "page_size": 1},
    ):
        response = api_client.get(base, params=params)
        assert response.status_code == 422, params


def test_pagination_is_stable_and_bounded(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    _seed_ledger(migrator_engine, workspace_id=workspace_id, user_id=user_id)
    authenticate(api_app, user_id)
    base = f"/api/v1/workspaces/{workspace_id}/fee-obligations"

    all_response = api_client.get(base, params={"page_size": 100})
    all_ids = [item["id"] for item in all_response.json()["obligations"]]
    assert len(all_ids) == 6

    collected: list[str] = []
    for page in (1, 2, 3):
        response = api_client.get(base, params={"page": page, "page_size": 2})
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 6
        assert body["page"] == page
        assert body["page_size"] == 2
        assert body["total_pages"] == 3
        collected.extend(item["id"] for item in body["obligations"])
    assert collected == all_ids
    assert len(set(collected)) == 6


def test_detail_missing_and_foreign_workspace_ids(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    other_user_id = uuid.uuid4()
    other_workspace_id = workspace_factory(other_user_id)
    ids = _seed_ledger(migrator_engine, workspace_id=workspace_id, user_id=user_id)
    other_ids = _seed_ledger(
        migrator_engine,
        workspace_id=other_workspace_id,
        user_id=other_user_id,
    )
    authenticate(api_app, user_id)

    own = api_client.get(f"/api/v1/workspaces/{workspace_id}/fee-obligations/{ids['pending']}")
    missing = api_client.get(f"/api/v1/workspaces/{workspace_id}/fee-obligations/{uuid.uuid4()}")
    foreign_id = api_client.get(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations/{other_ids['pending']}"
    )
    foreign_workspace = api_client.get(
        f"/api/v1/workspaces/{other_workspace_id}/fee-obligations/{other_ids['pending']}"
    )
    forged_query = api_client.get(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations",
        params={"workspace_id": str(other_workspace_id), "page_size": 100},
    )

    assert own.status_code == 200
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "fee_obligation_not_found"
    assert foreign_id.status_code == 404
    assert foreign_id.json()["error"]["code"] == "fee_obligation_not_found"
    assert foreign_workspace.status_code == 404
    assert foreign_workspace.json()["error"]["code"] == "workspace_not_found"
    assert forged_query.status_code == 200
    assert {item["id"] for item in forged_query.json()["obligations"]} == {
        str(ids["pending"]),
        str(ids["partially_paid"]),
        str(ids["paid"]),
        str(ids["waived"]),
        str(ids["cancelled"]),
        str(ids["archived_student_obligation"]),
    }


@pytest.mark.parametrize("role", ["owner", "admin", "tutor", "viewer"])
def test_all_roles_can_read(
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
    ids = _seed_ledger(migrator_engine, workspace_id=workspace_id, user_id=user_id)
    authenticate(api_app, user_id)

    listed = api_client.get(f"/api/v1/workspaces/{workspace_id}/fee-obligations")
    detail = api_client.get(f"/api/v1/workspaces/{workspace_id}/fee-obligations/{ids['pending']}")
    assert listed.status_code == 200
    assert detail.status_code == 200


def test_unauthenticated_and_demo_token_are_rejected(
    api_client: TestClient,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    workspace_id = workspace_factory(uuid.uuid4())
    base = f"/api/v1/workspaces/{workspace_id}/fee-obligations"
    assert api_client.get(base).status_code == 401
    assert api_client.get(base, headers={"X-Demo-Token": "a" * 64}).status_code == 401


def test_read_api_rls_isolates_app_role(
    migrator_engine: Engine,
    app_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    other_user_id = uuid.uuid4()
    other_workspace_id = workspace_factory(other_user_id)
    _seed_ledger(migrator_engine, workspace_id=workspace_id, user_id=user_id)
    _seed_ledger(migrator_engine, workspace_id=other_workspace_id, user_id=other_user_id)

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
                text(
                    "SELECT count(*) FROM fee_obligation_balances "
                    "WHERE workspace_id = :workspace_id"
                ),
                {"workspace_id": workspace_id},
            )
            == 6
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM fee_obligation_balances "
                    "WHERE workspace_id = :workspace_id"
                ),
                {"workspace_id": other_workspace_id},
            )
            == 0
        )
    with _app_role_connection(
        app_engine,
        user_id=user_id,
        workspace_id=None,
    ) as connection:
        assert connection.scalar(text("SELECT count(*) FROM fee_obligation_balances")) == 0


def test_stable_ordering_uses_due_period_and_id(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    first_student = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="First Ordering Student",
    )
    second_student = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Second Ordering Student",
    )
    earlier_period = _create_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=first_student,
        fee_structure_id=None,
        period_start=date(2025, 12, 1),
        period_end=date(2025, 12, 31),
        due_date=date(2026, 1, 10),
    )
    tied_period = _create_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=first_student,
        fee_structure_id=None,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        due_date=date(2026, 1, 10),
    )
    tied_period_other_student = _create_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=second_student,
        fee_structure_id=None,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        due_date=date(2026, 1, 10),
    )
    authenticate(api_app, user_id)

    response = api_client.get(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations",
        params={"page_size": 100},
    )
    assert response.status_code == 200
    ids = [item["id"] for item in response.json()["obligations"]]
    assert ids == [
        str(earlier_period),
        *sorted([str(tied_period), str(tied_period_other_student)]),
    ]
