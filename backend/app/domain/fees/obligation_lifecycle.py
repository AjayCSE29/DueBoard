from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.domain.audit.service import record_audit_event
from app.domain.enums import ActorType, Capability
from app.domain.fees.models import FeeObligation
from app.domain.identity.capabilities import require_capability

MAX_REASON_LENGTH = 1000


def _clean_reason(reason: str) -> str:
    cleaned = reason.strip()
    if not cleaned:
        raise AppError(422, "validation_error", "A reason is required.")
    if len(cleaned) > MAX_REASON_LENGTH:
        raise AppError(422, "validation_error", "The reason is too long.")
    return cleaned


def _obligation_for_update(
    session: Session,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
) -> FeeObligation:
    # Future payment posting must lock this same obligation row before
    # re-checking lifecycle state and inserting posted allocations.
    obligation = session.scalar(
        select(FeeObligation)
        .where(
            FeeObligation.workspace_id == workspace_id,
            FeeObligation.id == obligation_id,
        )
        .with_for_update()
    )
    if obligation is None:
        raise AppError(404, "fee_obligation_not_found", "The fee obligation was not found.")
    return obligation


def _paid_paise(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    obligation_id: uuid.UUID,
) -> int:
    row = (
        session.execute(
            text(
                "SELECT paid_paise FROM fee_obligation_balances "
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
    if not isinstance(paid, int):
        raise AppError(
            500,
            "obligation_balance_unavailable",
            "The obligation balance is unavailable.",
        )
    return paid


def waive_fee_obligation(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    obligation_id: uuid.UUID,
    reason: str,
) -> FeeObligation:
    require_capability(actor_role, Capability.MANAGE_FEES)
    cleaned_reason = _clean_reason(reason)

    obligation = _obligation_for_update(session, workspace_id, obligation_id)
    if obligation.lifecycle_status == "waived":
        return obligation
    if obligation.lifecycle_status == "cancelled":
        raise AppError(
            409,
            "invalid_lifecycle_transition",
            "A cancelled obligation cannot be waived.",
        )

    paid_paise = _paid_paise(
        session,
        workspace_id=workspace_id,
        obligation_id=obligation.id,
    )
    if paid_paise >= obligation.amount_paise:
        raise AppError(
            409,
            "obligation_fully_paid",
            "A fully paid obligation cannot be waived.",
        )

    obligation.lifecycle_status = "waived"
    obligation.waived_reason = cleaned_reason
    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="fee_obligation.waived",
        entity_type="fee_obligation",
        entity_id=obligation.id,
        before_state={"lifecycle_status": "active"},
        after_state={
            "lifecycle_status": "waived",
            "waived_reason": cleaned_reason,
        },
        metadata={"reason": cleaned_reason},
    )
    return obligation


def cancel_fee_obligation(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    obligation_id: uuid.UUID,
    reason: str,
) -> FeeObligation:
    require_capability(actor_role, Capability.MANAGE_FEES)
    cleaned_reason = _clean_reason(reason)

    obligation = _obligation_for_update(session, workspace_id, obligation_id)
    if obligation.lifecycle_status == "cancelled":
        return obligation
    if obligation.lifecycle_status == "waived":
        raise AppError(
            409,
            "invalid_lifecycle_transition",
            "A waived obligation cannot be cancelled.",
        )

    paid_paise = _paid_paise(
        session,
        workspace_id=workspace_id,
        obligation_id=obligation.id,
    )
    if paid_paise > 0:
        raise AppError(
            409,
            "obligation_has_posted_allocations",
            "An obligation with posted payments cannot be cancelled.",
        )

    obligation.lifecycle_status = "cancelled"
    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="fee_obligation.cancelled",
        entity_type="fee_obligation",
        entity_id=obligation.id,
        before_state={"lifecycle_status": "active"},
        after_state={"lifecycle_status": "cancelled"},
        metadata={"reason": cleaned_reason},
    )
    return obligation
