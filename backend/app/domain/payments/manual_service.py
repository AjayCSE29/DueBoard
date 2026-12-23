from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.domain.audit.service import record_audit_event
from app.domain.enums import ActorType, Capability
from app.domain.fees.obligation_locking import lock_fee_obligation
from app.domain.idempotency.service import (
    canonical_request_hash,
    get_idempotency_key,
    lock_idempotency_key,
    normalize_idempotency_key,
    save_idempotency_response,
)
from app.domain.identity.capabilities import require_capability
from app.domain.imports.models import ImportedTransaction
from app.domain.outbox.service import enqueue_outbox_event
from app.domain.payments.models import PaymentAllocation

MANUAL_PAYMENT_ENDPOINT = "POST /api/v1/workspaces/{workspace_id}/payments/manual"
MANUAL_PAYMENT_RESPONSE_STATUS = 201
IDEMPOTENCY_TTL = timedelta(hours=24)
MAX_REFERENCE_LENGTH = 200
_BIGINT_MAX = 2**63 - 1


@dataclass(frozen=True, slots=True)
class ManualPaymentResult:
    response_status: int
    response_body: dict[str, Any]


@dataclass(frozen=True, slots=True)
class _ObligationBalance:
    paid_paise: int
    outstanding_paise: int
    settlement_status: str


def _validate_amount(amount_paise: int) -> None:
    if isinstance(amount_paise, bool) or not isinstance(amount_paise, int):
        raise AppError(422, "validation_error", "amount_paise must be an integer.")
    if amount_paise <= 0:
        raise AppError(422, "validation_error", "amount_paise must be positive.")
    if amount_paise > _BIGINT_MAX:
        raise AppError(422, "validation_error", "amount_paise is too large.")


def _normalize_reference(reference: str | None) -> str | None:
    if reference is None:
        return None
    cleaned = reference.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_REFERENCE_LENGTH:
        raise AppError(422, "validation_error", "reference is too long.")
    return cleaned


def _database_clock(session: Session) -> datetime:
    value = session.scalar(text("SELECT clock_timestamp()"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise AppError(500, "database_clock_unavailable", "The database clock is unavailable.")
    return value


def _balance(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
) -> _ObligationBalance:
    row = (
        session.execute(
            text(
                "SELECT paid_paise, outstanding_paise, settlement_status "
                "FROM fee_obligation_balances "
                "WHERE workspace_id = :workspace_id AND obligation_id = :obligation_id"
            ),
            {"workspace_id": workspace_id, "obligation_id": obligation_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise AppError(
            500,
            "obligation_balance_unavailable",
            "The obligation balance is unavailable.",
        )
    paid = row["paid_paise"]
    outstanding = row["outstanding_paise"]
    settlement_status = row["settlement_status"]
    if (
        not isinstance(paid, int)
        or not isinstance(outstanding, int)
        or not isinstance(settlement_status, str)
    ):
        raise AppError(
            500,
            "obligation_balance_unavailable",
            "The obligation balance is unavailable.",
        )
    return _ObligationBalance(
        paid_paise=paid,
        outstanding_paise=outstanding,
        settlement_status=settlement_status,
    )


def _response_body(
    *,
    transaction: ImportedTransaction,
    allocation: PaymentAllocation,
    obligation_id: uuid.UUID,
    amount_paise: int,
    txn_date: date,
    balance: _ObligationBalance,
) -> dict[str, Any]:
    return {
        "transaction_id": str(transaction.id),
        "allocation_id": str(allocation.id),
        "obligation_id": str(obligation_id),
        "amount_paise": amount_paise,
        "txn_date": txn_date.isoformat(),
        "origin": "manual",
        "allocation_status": allocation.status,
        "paid_paise": balance.paid_paise,
        "outstanding_paise": balance.outstanding_paise,
        "settlement_status": balance.settlement_status,
    }


def record_manual_payment(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    obligation_id: uuid.UUID,
    amount_paise: int,
    txn_date: date,
    reference: str | None,
    idempotency_key: str,
) -> ManualPaymentResult:
    require_capability(actor_role, Capability.MANAGE_FEES)
    _validate_amount(amount_paise)
    if isinstance(txn_date, datetime) or not isinstance(txn_date, date):
        raise AppError(422, "validation_error", "txn_date must be an ISO calendar date.")
    cleaned_reference = _normalize_reference(reference)
    key = normalize_idempotency_key(idempotency_key)
    request_hash = canonical_request_hash(
        {
            "obligation_id": str(obligation_id),
            "amount_paise": amount_paise,
            "txn_date": txn_date.isoformat(),
            "reference": cleaned_reference,
        }
    )

    lock_idempotency_key(session, workspace_id=workspace_id, key=key)
    existing = get_idempotency_key(session, workspace_id=workspace_id, key=key)
    if existing is not None:
        if existing.endpoint != MANUAL_PAYMENT_ENDPOINT or existing.request_hash != request_hash:
            raise AppError(
                409,
                "idempotency_conflict",
                "This idempotency key was already used for a different request.",
            )
        if existing.response_status is None or existing.response_body is None:
            raise AppError(
                409,
                "idempotency_conflict",
                "This idempotency key has no completed response.",
            )
        # Expired keys are deliberately replayed/conflicted, never recycled.
        return ManualPaymentResult(
            response_status=existing.response_status,
            response_body=dict(existing.response_body),
        )

    obligation = lock_fee_obligation(session, workspace_id, obligation_id)
    if obligation.lifecycle_status != "active":
        raise AppError(
            409,
            "obligation_not_payable",
            "Only an active obligation can receive a payment.",
        )

    before = _balance(session, workspace_id=workspace_id, obligation_id=obligation.id)
    if before.outstanding_paise <= 0:
        raise AppError(
            409,
            "obligation_fully_paid",
            "The obligation is already fully paid.",
        )
    if amount_paise > before.outstanding_paise:
        raise AppError(
            409,
            "over_allocation",
            "The payment exceeds the outstanding balance.",
        )

    existing_allocation = session.scalar(
        select(PaymentAllocation.id).where(
            PaymentAllocation.workspace_id == workspace_id,
            PaymentAllocation.idempotency_key == key,
        )
    )
    if existing_allocation is not None:
        raise AppError(
            409,
            "idempotency_conflict",
            "This idempotency key conflicts with an existing allocation.",
        )

    confirmed_at = _database_clock(session)
    transaction = ImportedTransaction(
        workspace_id=workspace_id,
        origin="manual",
        import_id=None,
        source_row_number=None,
        txn_date=txn_date,
        amount_paise=amount_paise,
        direction="credit",
        reference=cleaned_reference,
        description_raw=None,
        description_normalized=None,
        dedupe_fingerprint=None,
        duplicate_of_transaction_id=None,
        created_by=actor.user_id,
        status="confirmed",
    )
    allocation = PaymentAllocation(
        workspace_id=workspace_id,
        transaction_id=transaction.id,
        obligation_id=obligation.id,
        amount_paise=amount_paise,
        confirmed_by=actor.user_id,
        confirmed_at=confirmed_at,
        status="posted",
        idempotency_key=key,
    )
    try:
        with session.begin_nested():
            session.add(transaction)
            session.flush()
            allocation.transaction_id = transaction.id
            session.add(allocation)
            session.flush()
    except IntegrityError as exc:
        raise AppError(
            409,
            "idempotency_conflict",
            "This idempotency key conflicts with an existing allocation.",
        ) from exc

    after = _balance(session, workspace_id=workspace_id, obligation_id=obligation.id)
    body = _response_body(
        transaction=transaction,
        allocation=allocation,
        obligation_id=obligation.id,
        amount_paise=amount_paise,
        txn_date=txn_date,
        balance=after,
    )

    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="payment.manual_recorded",
        entity_type="payment_allocation",
        entity_id=allocation.id,
        after_state={
            "origin": "manual",
            "status": "posted",
            "amount_paise": amount_paise,
        },
        metadata={
            "transaction_id": str(transaction.id),
            "allocation_id": str(allocation.id),
            "obligation_id": str(obligation.id),
            "origin": "manual",
            "amount_paise": amount_paise,
            "txn_date": txn_date.isoformat(),
        },
    )
    enqueue_outbox_event(
        session,
        workspace_id=workspace_id,
        aggregate_type="payment_allocation",
        aggregate_id=allocation.id,
        event_type="payment.manual_recorded",
        payload={
            "transaction_id": str(transaction.id),
            "allocation_id": str(allocation.id),
            "obligation_id": str(obligation.id),
            "origin": "manual",
            "amount_paise": amount_paise,
        },
    )
    save_idempotency_response(
        session,
        workspace_id=workspace_id,
        key=key,
        endpoint=MANUAL_PAYMENT_ENDPOINT,
        request_hash=request_hash,
        response_status=MANUAL_PAYMENT_RESPONSE_STATUS,
        response_body=body,
        expires_at=confirmed_at + IDEMPOTENCY_TTL,
    )
    return ManualPaymentResult(
        response_status=MANUAL_PAYMENT_RESPONSE_STATUS,
        response_body=body,
    )
