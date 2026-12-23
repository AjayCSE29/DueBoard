from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta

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
from app.domain.idempotency.models import IdempotencyKey
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.outbox.models import OutboxEvent
from app.domain.payments.manual_service import (
    ManualPaymentResult,
    record_manual_payment,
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
    amount_paise: int = 450_000,
    period_start: date = date(2026, 1, 1),
    period_end: date = date(2026, 1, 31),
    due_date: date = date(2026, 1, 10),
    lifecycle_status: str = "active",
    waived_reason: str | None = None,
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
        lifecycle_status=lifecycle_status,
        waived_reason=waived_reason,
    )


def _payment_body(
    obligation_id: uuid.UUID,
    *,
    amount_paise: int = 200_000,
    txn_date: date = date(2026, 1, 12),
    reference: str | None = None,
) -> dict[str, object]:
    return {
        "obligation_id": str(obligation_id),
        "amount_paise": amount_paise,
        "txn_date": txn_date.isoformat(),
        "reference": reference,
    }


def _post_payment(
    client: TestClient,
    workspace_id: uuid.UUID,
    *,
    key: str,
    body: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
):
    request_headers = {"Idempotency-Key": key}
    if headers:
        request_headers.update(headers)
    return client.post(
        f"/api/v1/workspaces/{workspace_id}/payments/manual",
        json=body,
        headers=request_headers,
    )


def _manual_transactions(engine: Engine, workspace_id: uuid.UUID) -> list[ImportedTransaction]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(ImportedTransaction)
                .where(ImportedTransaction.workspace_id == workspace_id)
                .order_by(ImportedTransaction.created_at)
            ).all()
        )


def _allocations(engine: Engine, workspace_id: uuid.UUID) -> list[PaymentAllocation]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(PaymentAllocation)
                .where(PaymentAllocation.workspace_id == workspace_id)
                .order_by(PaymentAllocation.created_at)
            ).all()
        )


def _payment_audit(engine: Engine, workspace_id: uuid.UUID) -> list[AuditEvent]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.workspace_id == workspace_id,
                    AuditEvent.action == "payment.manual_recorded",
                )
                .order_by(AuditEvent.sequence)
            ).all()
        )


def _outbox(engine: Engine, workspace_id: uuid.UUID) -> list[OutboxEvent]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(OutboxEvent)
                .where(
                    OutboxEvent.workspace_id == workspace_id,
                    OutboxEvent.event_type == "payment.manual_recorded",
                )
                .order_by(OutboxEvent.created_at)
            ).all()
        )


def _idempotency(
    engine: Engine,
    workspace_id: uuid.UUID,
    key: str,
) -> IdempotencyKey | None:
    with Session(engine) as session:
        return session.get(IdempotencyKey, (workspace_id, key))


def _obligation(engine: Engine, obligation_id: uuid.UUID) -> FeeObligation:
    with Session(engine) as session:
        obligation = session.get(FeeObligation, obligation_id)
        assert obligation is not None
        return obligation


def _statement_import_count(engine: Engine, workspace_id: uuid.UUID) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(StatementImport)
                .where(StatementImport.workspace_id == workspace_id)
            )
            or 0
        )


def _view(engine: Engine, workspace_id: uuid.UUID, obligation_id: uuid.UUID) -> dict[str, object]:
    rows = _view_rows(
        engine,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
    )
    assert len(rows) == 1
    return rows[0]


def _direct_payment(
    engine: Engine,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
    amount_paise: int = 200_000,
    key: str,
    txn_date: date = date(2026, 1, 12),
    reference: str | None = None,
) -> ManualPaymentResult:
    with Session(engine) as session, session.begin():
        set_user_context(session, user_id)
        set_workspace_context(session, workspace_id)
        return record_manual_payment(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            amount_paise=amount_paise,
            txn_date=txn_date,
            reference=reference,
            idempotency_key=key,
        )


def test_one_paise_manual_payment(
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
        display_name="One Paise Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    response = _post_payment(
        api_client,
        workspace_id,
        key="one-paise-key-0001",
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["origin"] == "manual"
    assert body["allocation_status"] == "posted"
    assert body["amount_paise"] == 1
    assert body["paid_paise"] == 1
    assert body["outstanding_paise"] == 449_999
    assert body["settlement_status"] == "partially_paid"

    transactions = _manual_transactions(migrator_engine, workspace_id)
    allocations = _allocations(migrator_engine, workspace_id)
    assert len(transactions) == len(allocations) == 1
    transaction = transactions[0]
    allocation = allocations[0]
    assert transaction.origin == "manual"
    assert transaction.import_id is None
    assert transaction.source_row_number is None
    assert transaction.dedupe_fingerprint is None
    assert transaction.created_by == user_id
    assert transaction.direction == "credit"
    assert transaction.status == "confirmed"
    assert transaction.amount_paise == 1
    assert transaction.txn_date == date(2026, 1, 12)
    assert allocation.transaction_id == transaction.id
    assert allocation.obligation_id == obligation_id
    assert allocation.amount_paise == transaction.amount_paise
    assert allocation.confirmed_by == user_id
    assert allocation.confirmed_at.tzinfo is not None
    assert allocation.status == "posted"
    assert allocation.idempotency_key == "one-paise-key-0001"
    assert _statement_import_count(migrator_engine, workspace_id) == 0
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "active"
    view = _view(migrator_engine, workspace_id, obligation_id)
    assert view["paid_paise"] == 1
    assert view["outstanding_paise"] == 449_999
    assert view["settlement_status"] == "partially_paid"


def test_partial_and_exact_balance_payments(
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
        display_name="Balance Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    partial = _post_payment(
        api_client,
        workspace_id,
        key="partial-key-0001",
        body=_payment_body(obligation_id, amount_paise=200_000),
    )
    assert partial.status_code == 201
    assert partial.json()["paid_paise"] == 200_000
    assert partial.json()["outstanding_paise"] == 250_000
    assert partial.json()["settlement_status"] == "partially_paid"

    exact = _post_payment(
        api_client,
        workspace_id,
        key="exact-key-000001",
        body=_payment_body(obligation_id, amount_paise=250_000),
    )
    assert exact.status_code == 201
    assert exact.json()["paid_paise"] == 450_000
    assert exact.json()["outstanding_paise"] == 0
    assert exact.json()["settlement_status"] == "paid"
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 2
    assert len(_allocations(migrator_engine, workspace_id)) == 2


def test_over_allocation_is_rejected(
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
        display_name="Overpay Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)

    response = _post_payment(
        api_client,
        workspace_id,
        key="overpay-key-0001",
        body=_payment_body(obligation_id, amount_paise=450_001),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "over_allocation"
    assert _manual_transactions(migrator_engine, workspace_id) == []
    assert _allocations(migrator_engine, workspace_id) == []
    assert _payment_audit(migrator_engine, workspace_id) == []
    assert _outbox(migrator_engine, workspace_id) == []
    assert _idempotency(migrator_engine, workspace_id, "overpay-key-0001") is None


def test_fully_paid_obligation_rejects_payment(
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
        display_name="Fully Paid Student",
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
        txn_date=date(2026, 1, 11),
    )
    before_transactions = len(_manual_transactions(migrator_engine, workspace_id))
    before_allocations = len(_allocations(migrator_engine, workspace_id))
    authenticate(api_app, user_id)

    response = _post_payment(
        api_client,
        workspace_id,
        key="paid-key-0000001",
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "obligation_fully_paid"
    assert len(_manual_transactions(migrator_engine, workspace_id)) == before_transactions
    assert len(_allocations(migrator_engine, workspace_id)) == before_allocations


@pytest.mark.parametrize(
    ("status", "reason"),
    [("waived", "Synthetic waiver"), ("cancelled", None)],
)
def test_terminal_lifecycle_obligations_reject_payment(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    status: str,
    reason: str | None,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Terminal Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        lifecycle_status=status,
        waived_reason=reason,
    )
    authenticate(api_app, user_id)

    response = _post_payment(
        api_client,
        workspace_id,
        key=f"terminal-{status}-key",
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "obligation_not_payable"
    assert _manual_transactions(migrator_engine, workspace_id) == []
    assert _allocations(migrator_engine, workspace_id) == []


@pytest.mark.parametrize(
    "amount_paise",
    [0, -1, 100.0, 100.5, True, False, 2**63, "100", None],
)
def test_manual_payment_amount_validation(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    amount_paise: object,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Amount Validation Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    body = _payment_body(obligation_id)
    body["amount_paise"] = amount_paise

    response = _post_payment(
        api_client,
        workspace_id,
        key="amount-invalid-key",
        body=body,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert _manual_transactions(migrator_engine, workspace_id) == []


@pytest.mark.parametrize(
    "body",
    [
        {"amount_paise": 100, "txn_date": "2026-01-12"},
        {"obligation_id": "not-a-uuid", "amount_paise": 100, "txn_date": "2026-01-12"},
        {"obligation_id": str(uuid.uuid4()), "amount_paise": 100, "txn_date": "2026-02-30"},
        {"obligation_id": str(uuid.uuid4()), "amount_paise": 100, "txn_date": "01/02/2026"},
        {
            "obligation_id": str(uuid.uuid4()),
            "amount_paise": 100,
            "txn_date": "2026-01-12",
            "reference": "x" * 201,
        },
        {
            "obligation_id": str(uuid.uuid4()),
            "amount_paise": 100,
            "txn_date": "2026-01-12",
            "workspace_id": str(uuid.uuid4()),
        },
        {
            "obligation_id": str(uuid.uuid4()),
            "amount_paise": 100,
            "txn_date": "2026-01-12",
            "status": "confirmed",
        },
        {
            "obligation_id": str(uuid.uuid4()),
            "amount_paise": 100,
            "txn_date": "2026-01-12",
            "transaction_id": str(uuid.uuid4()),
        },
        {
            "obligation_id": str(uuid.uuid4()),
            "amount_paise": 100,
            "txn_date": "2026-01-12",
            "allocation_id": str(uuid.uuid4()),
        },
        {
            "obligation_id": str(uuid.uuid4()),
            "amount_paise": 100,
            "txn_date": "2026-01-12",
            "bank_verified": True,
        },
    ],
    ids=[
        "missing-obligation",
        "bad-obligation",
        "bad-date",
        "non-iso-date",
        "long-reference",
        "workspace-field",
        "status-field",
        "transaction-field",
        "allocation-field",
        "bank-verification-field",
    ],
)
def test_manual_payment_body_validation(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    body: dict[str, object],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Body Validation Student",
    )
    _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    response = _post_payment(
        api_client,
        workspace_id,
        key="body-invalid-key",
        body=body,
    )
    assert response.status_code == 422
    assert _manual_transactions(migrator_engine, workspace_id) == []


def test_missing_idempotency_key_is_rejected(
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
        display_name="Missing Key Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    response = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/payments/manual",
        json=_payment_body(obligation_id),
    )
    assert response.status_code == 422
    assert _manual_transactions(migrator_engine, workspace_id) == []


def test_reference_is_trimmed_and_not_leaked_to_audit_or_outbox(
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
        display_name="Reference Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    reference = "  UPI/REF/PRIVATE/123  "
    response = _post_payment(
        api_client,
        workspace_id,
        key="reference-key-0001",
        body=_payment_body(obligation_id, reference=reference),
    )
    assert response.status_code == 201
    transaction = _manual_transactions(migrator_engine, workspace_id)[0]
    assert transaction.reference == "UPI/REF/PRIVATE/123"
    serialized = json.dumps(
        [
            {
                "before": event.before_state,
                "after": event.after_state,
                "metadata": event.metadata_json,
            }
            for event in _payment_audit(migrator_engine, workspace_id)
        ]
        + [
            {
                "payload": event.payload,
            }
            for event in _outbox(migrator_engine, workspace_id)
        ],
        default=str,
    )
    assert "UPI/REF/PRIVATE/123" not in serialized


def test_idempotent_replay_returns_original_response_after_state_change(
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
        display_name="Replay Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    key = "replay-key-00001"
    body = _payment_body(obligation_id, amount_paise=100_000)

    first = _post_payment(api_client, workspace_id, key=key, body=body)
    assert first.status_code == 201
    original = first.json()
    assert original["settlement_status"] == "partially_paid"
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1

    waiver = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/fee-obligations/{obligation_id}/waive",
        json={"reason": "Later state change"},
    )
    assert waiver.status_code == 200

    replay = _post_payment(api_client, workspace_id, key=key, body=body)
    assert replay.status_code == 201
    assert replay.json() == original
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1
    assert len(_allocations(migrator_engine, workspace_id)) == 1
    assert len(_payment_audit(migrator_engine, workspace_id)) == 1
    assert len(_outbox(migrator_engine, workspace_id)) == 1
    record = _idempotency(migrator_engine, workspace_id, key)
    assert record is not None
    assert record.response_status == 201
    assert record.response_body == original


def test_same_key_different_body_and_endpoint_conflict(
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
        display_name="Idempotency Conflict Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    key = "conflict-key-0001"

    first = _post_payment(
        api_client,
        workspace_id,
        key=key,
        body=_payment_body(obligation_id, amount_paise=100_000),
    )
    assert first.status_code == 201
    changed = _post_payment(
        api_client,
        workspace_id,
        key=key,
        body=_payment_body(obligation_id, amount_paise=150_000),
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "idempotency_conflict"
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1

    other_workspace_key = "other-endpoint-key"
    with Session(migrator_engine) as session, session.begin():
        session.add(
            IdempotencyKey(
                workspace_id=workspace_id,
                key=other_workspace_key,
                endpoint="POST /another/endpoint",
                request_hash="a" * 64,
                response_status=200,
                response_body={"ok": True},
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    endpoint_conflict = _post_payment(
        api_client,
        workspace_id,
        key=other_workspace_key,
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert endpoint_conflict.status_code == 409
    assert endpoint_conflict.json()["error"]["code"] == "idempotency_conflict"
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1


def test_different_keys_and_workspaces_create_distinct_payments(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    other_workspace_id = workspace_factory(uuid.uuid4())
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Multi Payment Student",
    )
    other_student_id = _create_student(
        migrator_engine,
        workspace_id=other_workspace_id,
        display_name="Other Multi Payment Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    other_obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=other_workspace_id,
        student_id=other_student_id,
    )
    authenticate(api_app, user_id)

    first = _post_payment(
        api_client,
        workspace_id,
        key="multi-key-000001",
        body=_payment_body(obligation_id, amount_paise=100_000),
    )
    second = _post_payment(
        api_client,
        workspace_id,
        key="multi-key-000002",
        body=_payment_body(obligation_id, amount_paise=100_000),
    )
    assert first.status_code == second.status_code == 201
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 2
    assert _view(migrator_engine, workspace_id, obligation_id)["paid_paise"] == 200_000

    other_user_id = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        from app.domain.identity.models import WorkspaceMember

        session.add(
            WorkspaceMember(
                workspace_id=other_workspace_id,
                user_id=other_user_id,
                role="owner",
            )
        )
    authenticate(api_app, other_user_id)
    other = _post_payment(
        api_client,
        other_workspace_id,
        key="multi-key-000001",
        body=_payment_body(other_obligation_id, amount_paise=100_000),
    )
    assert other.status_code == 201
    assert len(_manual_transactions(migrator_engine, other_workspace_id)) == 1


def test_expired_idempotency_key_is_not_recycled(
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
        display_name="Expired Key Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    key = "expired-key-0001"
    body = _payment_body(obligation_id, amount_paise=100_000)
    first = _post_payment(api_client, workspace_id, key=key, body=body)
    assert first.status_code == 201
    original = first.json()
    with Session(migrator_engine) as session, session.begin():
        record = session.get(IdempotencyKey, (workspace_id, key))
        assert record is not None
        record.created_at = datetime.now(UTC) - timedelta(days=2)
        record.expires_at = datetime.now(UTC) - timedelta(days=1)

    replay = _post_payment(api_client, workspace_id, key=key, body=body)
    assert replay.status_code == 201
    assert replay.json() == original
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1

    changed = _post_payment(
        api_client,
        workspace_id,
        key=key,
        body=_payment_body(obligation_id, amount_paise=200_000),
    )
    assert changed.status_code == 409
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1


def _run_two(
    engine: Engine,
    first: Callable[[Session], object],
    second: Callable[[Session], object],
) -> tuple[object, object]:
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}
    errors: list[BaseException] = []

    def run(key: str, operation: Callable[[Session], object]) -> None:
        try:
            barrier.wait(timeout=10)
            with Session(engine, expire_on_commit=False) as session, session.begin():
                results[key] = operation(session)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first_thread = threading.Thread(target=run, args=("first", first))
    second_thread = threading.Thread(target=run, args=("second", second))
    first_thread.start()
    second_thread.start()
    first_thread.join(timeout=15)
    second_thread.join(timeout=15)
    assert not first_thread.is_alive()
    assert not second_thread.is_alive()
    if errors:
        raise errors[0]
    return results["first"], results["second"]


def test_concurrent_identical_idempotent_requests_create_one_payment(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Concurrent Idempotency Student",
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
    key = "concurrent-same-key-01"

    def configure(session: Session) -> None:
        set_user_context(session, user_id)
        set_workspace_context(session, workspace_id)

    def payment(session: Session) -> ManualPaymentResult:
        configure(session)
        return record_manual_payment(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            amount_paise=100_000,
            txn_date=date(2026, 1, 12),
            reference=None,
            idempotency_key=key,
        )

    try:
        first, second = _run_two(engine, payment, payment)
    finally:
        engine.dispose()

    assert isinstance(first, ManualPaymentResult)
    assert isinstance(second, ManualPaymentResult)
    assert first.response_body == second.response_body
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1
    assert len(_allocations(migrator_engine, workspace_id)) == 1
    assert len(_payment_audit(migrator_engine, workspace_id)) == 1
    assert len(_outbox(migrator_engine, workspace_id)) == 1


def test_concurrent_same_key_different_bodies_cannot_both_succeed(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Concurrent Conflict Student",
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
    key = "concurrent-diff-key-01"
    barrier = threading.Barrier(2)
    results: list[str] = []
    errors: list[BaseException] = []

    def run(amount: int) -> None:
        try:
            barrier.wait(timeout=10)
            with Session(engine, expire_on_commit=False) as session, session.begin():
                set_user_context(session, user_id)
                set_workspace_context(session, workspace_id)
                record_manual_payment(
                    session,
                    workspace_id=workspace_id,
                    actor=AuthenticatedUser(user_id=user_id),
                    actor_role="owner",
                    obligation_id=obligation_id,
                    amount_paise=amount,
                    txn_date=date(2026, 1, 12),
                    reference=None,
                    idempotency_key=key,
                )
            results.append("ok")
        except AppError as exc:
            results.append(f"error:{exc.status_code}:{exc.code}")
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first = threading.Thread(target=run, args=(100_000,))
    second = threading.Thread(target=run, args=(150_000,))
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
    assert sorted(results) == ["error:409:idempotency_conflict", "ok"]
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1


def test_concurrent_partial_payments_cannot_over_allocate(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Concurrent Balance Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        amount_paise=100_000,
    )
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )

    def operator(key: str) -> Callable[[Session], object]:
        def run(session: Session) -> object:
            return record_manual_payment(
                session,
                workspace_id=workspace_id,
                actor=AuthenticatedUser(user_id=user_id),
                actor_role="owner",
                obligation_id=obligation_id,
                amount_paise=60_000,
                txn_date=date(2026, 1, 12),
                reference=None,
                idempotency_key=key,
            )

        def wrapped(session: Session) -> object:
            set_user_context(session, user_id)
            set_workspace_context(session, workspace_id)
            try:
                return run(session)
            except AppError as exc:
                return exc

        return wrapped

    try:
        first, second = _run_two(
            engine,
            operator("concurrent-balance-1"),
            operator("concurrent-balance-2"),
        )
    finally:
        engine.dispose()

    successes = [item for item in (first, second) if isinstance(item, ManualPaymentResult)]
    failures = [item for item in (first, second) if isinstance(item, AppError)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0].code == "over_allocation"
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1
    assert _view(migrator_engine, workspace_id, obligation_id)["paid_paise"] == 60_000


def test_concurrent_exact_balance_payments_allow_one_payment(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Concurrent Exact Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        amount_paise=450_000,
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

    def run(key: str) -> None:
        try:
            barrier.wait(timeout=10)
            with Session(engine, expire_on_commit=False) as session, session.begin():
                set_user_context(session, user_id)
                set_workspace_context(session, workspace_id)
                record_manual_payment(
                    session,
                    workspace_id=workspace_id,
                    actor=AuthenticatedUser(user_id=user_id),
                    actor_role="owner",
                    obligation_id=obligation_id,
                    amount_paise=450_000,
                    txn_date=date(2026, 1, 12),
                    reference=None,
                    idempotency_key=key,
                )
            results.append("ok")
        except AppError as exc:
            results.append(f"error:{exc.status_code}:{exc.code}")
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first = threading.Thread(target=run, args=("concurrent-exact-key-1",))
    second = threading.Thread(target=run, args=("concurrent-exact-key-2",))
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
    assert sorted(results) == ["error:409:obligation_fully_paid", "ok"]
    assert len(_manual_transactions(migrator_engine, workspace_id)) == 1


def test_manual_payment_after_waiver_or_cancellation_is_rejected(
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
        display_name="Terminal Payment Student",
    )
    waived_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    cancelled_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
        period_start=date(2026, 2, 1),
        period_end=date(2026, 2, 28),
        due_date=date(2026, 2, 10),
    )
    authenticate(api_app, user_id)
    assert (
        api_client.post(
            f"/api/v1/workspaces/{workspace_id}/fee-obligations/{waived_id}/waive",
            json={"reason": "Terminal waiver"},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{workspace_id}/fee-obligations/{cancelled_id}/cancel",
            json={"reason": "Terminal cancellation"},
        ).status_code
        == 200
    )

    for obligation_id, key in (
        (waived_id, "terminal-payment-waived"),
        (cancelled_id, "terminal-payment-cancel"),
    ):
        response = _post_payment(
            api_client,
            workspace_id,
            key=key,
            body=_payment_body(obligation_id, amount_paise=1),
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "obligation_not_payable"
    assert _manual_transactions(migrator_engine, workspace_id) == []


@pytest.mark.parametrize(
    "target",
    [
        "app.domain.payments.manual_service.record_audit_event",
        "app.domain.payments.manual_service.enqueue_outbox_event",
    ],
)
def test_audit_or_outbox_failure_rolls_back_everything(
    api_app: FastAPI,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
    target: str,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Rollback Payment Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    key = "rollback-payment-key"

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced failure")

    monkeypatch.setattr(target, fail)
    with TestClient(api_app, raise_server_exceptions=False) as client:
        response = _post_payment(
            client,
            workspace_id,
            key=key,
            body=_payment_body(obligation_id),
        )
    assert response.status_code == 500
    assert _manual_transactions(migrator_engine, workspace_id) == []
    assert _allocations(migrator_engine, workspace_id) == []
    assert _payment_audit(migrator_engine, workspace_id) == []
    assert _outbox(migrator_engine, workspace_id) == []
    assert _idempotency(migrator_engine, workspace_id, key) is None


@pytest.mark.parametrize("role", ["owner", "admin", "tutor"])
def test_writer_roles_can_record_manual_payment(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    role: str,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    _set_role(migrator_engine, workspace_id=workspace_id, user_id=user_id, role=role)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name=f"{role} Payment Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    response = _post_payment(
        api_client,
        workspace_id,
        key=f"{role}-payment-key-01",
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert response.status_code == 201


def test_viewer_cannot_record_manual_payment(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    _set_role(migrator_engine, workspace_id=workspace_id, user_id=user_id, role="viewer")
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Viewer Payment Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    response = _post_payment(
        api_client,
        workspace_id,
        key="viewer-payment-key",
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert _manual_transactions(migrator_engine, workspace_id) == []


def test_unauthenticated_and_demo_token_are_rejected(
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    workspace_id = workspace_factory(uuid.uuid4())
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Unauthenticated Payment Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    url = f"/api/v1/workspaces/{workspace_id}/payments/manual"
    assert (
        api_client.post(
            url,
            json=_payment_body(obligation_id),
            headers={"Idempotency-Key": "unauth-payment-1"},
        ).status_code
        == 401
    )
    assert (
        api_client.post(
            url,
            json=_payment_body(obligation_id),
            headers={
                "Idempotency-Key": "demo-payment-key1",
                "X-Demo-Token": "a" * 64,
            },
        ).status_code
        == 401
    )


def test_foreign_workspace_and_obligation_are_denied(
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
        display_name="Own Payment Student",
    )
    other_student = _create_student(
        migrator_engine,
        workspace_id=other_workspace_id,
        display_name="Other Payment Student",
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

    foreign_id = _post_payment(
        api_client,
        workspace_id,
        key="foreign-id-payment",
        body=_payment_body(other_obligation),
    )
    foreign_workspace = _post_payment(
        api_client,
        other_workspace_id,
        key="foreign-ws-payment",
        body=_payment_body(other_obligation),
    )
    forged_body = _payment_body(own_obligation)
    forged_body["workspace_id"] = str(other_workspace_id)
    forged = _post_payment(
        api_client,
        workspace_id,
        key="forged-body-payment",
        body=forged_body,
    )
    assert foreign_id.status_code == 404
    assert foreign_id.json()["error"]["code"] == "fee_obligation_not_found"
    assert foreign_workspace.status_code == 404
    assert foreign_workspace.json()["error"]["code"] == "workspace_not_found"
    assert forged.status_code == 422
    assert _manual_transactions(migrator_engine, workspace_id) == []
    assert _manual_transactions(migrator_engine, other_workspace_id) == []


def test_payment_rls_isolates_app_role(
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
        display_name="RLS Payment Student",
    )
    other_student = _create_student(
        migrator_engine,
        workspace_id=other_workspace_id,
        display_name="Other RLS Payment Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    _create_active_obligation(
        migrator_engine,
        workspace_id=other_workspace_id,
        student_id=other_student,
    )
    _direct_payment(
        app_engine,
        user_id=user_id,
        workspace_id=workspace_id,
        obligation_id=obligation_id,
        amount_paise=100_000,
        key="rls-payment-key-1",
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
                text(
                    "SELECT count(*) FROM imported_transactions WHERE workspace_id = :workspace_id"
                ),
                {"workspace_id": workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM payment_allocations WHERE workspace_id = :workspace_id"),
                {"workspace_id": workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM imported_transactions WHERE workspace_id = :workspace_id"
                ),
                {"workspace_id": other_workspace_id},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM payment_allocations WHERE workspace_id = :workspace_id"),
                {"workspace_id": other_workspace_id},
            )
            == 0
        )
    with _app_role_connection(
        app_engine,
        user_id=user_id,
        workspace_id=None,
    ) as connection:
        assert connection.scalar(text("SELECT count(*) FROM imported_transactions")) == 0
        assert connection.scalar(text("SELECT count(*) FROM payment_allocations")) == 0


def test_concurrent_manual_payment_and_waiver_serialize(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Payment Waiver Race Student",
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
            with Session(engine, expire_on_commit=False) as session, session.begin():
                set_user_context(session, user_id)
                set_workspace_context(session, workspace_id)
                operation(session)
            results[key] = "ok"
        except AppError as exc:
            results[key] = f"error:{exc.status_code}:{exc.code}"
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    def payment(session: Session) -> object:
        return record_manual_payment(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            amount_paise=200_000,
            txn_date=date(2026, 1, 12),
            reference=None,
            idempotency_key="payment-waiver-race",
        )

    def waiver(session: Session) -> object:
        return waive_fee_obligation(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            reason="Concurrent waiver",
        )

    first = threading.Thread(target=run, args=("payment", payment))
    second = threading.Thread(target=run, args=("waiver", waiver))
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
    assert results["waiver"] == "ok"
    assert _obligation(migrator_engine, obligation_id).lifecycle_status == "waived"
    allocations = _allocations(migrator_engine, workspace_id)
    if allocations:
        assert results["payment"] == "ok"
        assert len(allocations) == 1
        assert len(_payment_audit(migrator_engine, workspace_id)) == 1
        assert len(_outbox(migrator_engine, workspace_id)) == 1
    else:
        assert results["payment"] == "error:409:obligation_not_payable"
        assert _payment_audit(migrator_engine, workspace_id) == []
        assert _outbox(migrator_engine, workspace_id) == []


def test_concurrent_manual_payment_and_cancellation_serialize(
    migrator_engine: Engine,
    integration_settings: Settings,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Payment Cancel Race Student",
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
            with Session(engine, expire_on_commit=False) as session, session.begin():
                set_user_context(session, user_id)
                set_workspace_context(session, workspace_id)
                operation(session)
            results[key] = "ok"
        except AppError as exc:
            results[key] = f"error:{exc.status_code}:{exc.code}"
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    def payment(session: Session) -> object:
        return record_manual_payment(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            amount_paise=200_000,
            txn_date=date(2026, 1, 12),
            reference=None,
            idempotency_key="payment-cancel-race",
        )

    def cancellation(session: Session) -> object:
        return cancel_fee_obligation(
            session,
            workspace_id=workspace_id,
            actor=AuthenticatedUser(user_id=user_id),
            actor_role="owner",
            obligation_id=obligation_id,
            reason="Concurrent cancellation",
        )

    first = threading.Thread(target=run, args=("payment", payment))
    second = threading.Thread(target=run, args=("cancellation", cancellation))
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
    lifecycle = _obligation(migrator_engine, obligation_id).lifecycle_status
    allocations = _allocations(migrator_engine, workspace_id)
    if lifecycle == "cancelled":
        assert results == {
            "payment": "error:409:obligation_not_payable",
            "cancellation": "ok",
        }
        assert allocations == []
        assert _payment_audit(migrator_engine, workspace_id) == []
        assert _outbox(migrator_engine, workspace_id) == []
    else:
        assert lifecycle == "active"
        assert results == {
            "payment": "ok",
            "cancellation": "error:409:obligation_has_posted_allocations",
        }
        assert len(allocations) == 1
        assert len(_payment_audit(migrator_engine, workspace_id)) == 1
        assert len(_outbox(migrator_engine, workspace_id)) == 1


@pytest.mark.parametrize("key", ["short", "x" * 129])
def test_idempotency_key_length_is_bounded(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
    workspace_factory: Callable[[uuid.UUID], uuid.UUID],
    key: str,
) -> None:
    user_id = uuid.uuid4()
    workspace_id = workspace_factory(user_id)
    student_id = _create_student(
        migrator_engine,
        workspace_id=workspace_id,
        display_name="Key Length Student",
    )
    obligation_id = _create_active_obligation(
        migrator_engine,
        workspace_id=workspace_id,
        student_id=student_id,
    )
    authenticate(api_app, user_id)
    response = _post_payment(
        api_client,
        workspace_id,
        key=key,
        body=_payment_body(obligation_id, amount_paise=1),
    )
    assert response.status_code == 422
    assert _manual_transactions(migrator_engine, workspace_id) == []
