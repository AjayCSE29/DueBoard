from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.domain.audit.models import AuditEvent
from app.domain.audit.service import record_audit_event
from app.domain.enums import ActorType, Capability
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.fees.periods import (
    PERIOD_POLICY_VERSION,
    FeePeriod,
    PartialPeriod,
    calculate_periods,
)
from app.domain.identity.capabilities import require_capability


@dataclass(frozen=True, slots=True)
class InsertedObligation:
    id: uuid.UUID
    fee_structure_id: uuid.UUID
    student_id: uuid.UUID
    period_start: date
    period_end: date
    due_date: date
    amount_paise: int
    lifecycle_status: str


@dataclass(frozen=True, slots=True)
class ExistingObligation:
    id: uuid.UUID
    period_start: date
    period_end: date
    due_date: date
    amount_paise: int
    lifecycle_status: str


@dataclass(frozen=True, slots=True)
class OverlapConflict:
    candidate: FeePeriod
    existing: list[ExistingObligation]


@dataclass(frozen=True, slots=True)
class MaterializationResult:
    policy_version: str
    workspace_timezone: str
    operation_id: uuid.UUID
    skipped_reason: str | None
    inserted: list[InsertedObligation]
    existing: list[ExistingObligation]
    overlaps: list[OverlapConflict]
    partial_periods: list[PartialPeriod]


def _workspace_zone(timezone: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise AppError(
            500,
            "workspace_timezone_invalid",
            "The workspace timezone is not configured correctly.",
        ) from exc


def _workspace_local_date(zone: ZoneInfo, now: datetime | None) -> date:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("now must be timezone-aware.")
    return moment.astimezone(zone).date()


def _fee_structure_for_update(
    session: Session,
    workspace_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
) -> FeeStructure:
    # Every structured-obligation creation path must take this parent lock
    # before overlap checks and inserts; the database unique index is the
    # final duplicate guard, not a replacement for serialization.
    structure = session.scalar(
        select(FeeStructure)
        .where(
            FeeStructure.workspace_id == workspace_id,
            FeeStructure.id == fee_structure_id,
        )
        .with_for_update()
    )
    if structure is None:
        raise AppError(404, "fee_structure_not_found", "The fee structure was not found.")
    return structure


def _latest_activation_date(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
    zone: ZoneInfo,
) -> date | None:
    event = session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.workspace_id == workspace_id,
            AuditEvent.entity_type == "fee_structure",
            AuditEvent.entity_id == fee_structure_id,
            AuditEvent.action == "fee_structure.activated",
        )
        .order_by(AuditEvent.sequence.desc())
        .limit(1)
    )
    if event is None:
        return None
    if event.created_at.tzinfo is None:
        raise AppError(
            500,
            "invalid_activation_timestamp",
            "The activation boundary timestamp is invalid.",
        )
    return event.created_at.astimezone(zone).date()


def _existing_obligations(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
) -> list[FeeObligation]:
    return list(
        session.scalars(
            select(FeeObligation)
            .where(
                FeeObligation.workspace_id == workspace_id,
                FeeObligation.fee_structure_id == fee_structure_id,
            )
            .order_by(FeeObligation.period_start, FeeObligation.period_end, FeeObligation.id)
        ).all()
    )


def _to_existing(obligation: FeeObligation) -> ExistingObligation:
    return ExistingObligation(
        id=obligation.id,
        period_start=obligation.period_start,
        period_end=obligation.period_end,
        due_date=obligation.due_date,
        amount_paise=obligation.amount_paise,
        lifecycle_status=obligation.lifecycle_status,
    )


def _is_exact(obligation: FeeObligation, period: FeePeriod) -> bool:
    return (
        obligation.period_start == period.period_start
        and obligation.period_end == period.period_end
    )


def _overlaps(obligation: FeeObligation, period: FeePeriod) -> bool:
    return (
        obligation.period_start <= period.period_end
        and period.period_start <= obligation.period_end
    )


def _insert_obligation(
    session: Session,
    *,
    structure: FeeStructure,
    period: FeePeriod,
) -> uuid.UUID | None:
    statement = (
        pg_insert(FeeObligation)
        .values(
            workspace_id=structure.workspace_id,
            student_id=structure.student_id,
            fee_structure_id=structure.id,
            period_start=period.period_start,
            period_end=period.period_end,
            due_date=period.due_date,
            amount_paise=structure.amount_paise,
            lifecycle_status="active",
            waived_reason=None,
        )
        .on_conflict_do_nothing(
            index_elements=[
                FeeObligation.workspace_id,
                FeeObligation.student_id,
                FeeObligation.fee_structure_id,
                FeeObligation.period_start,
                FeeObligation.period_end,
            ],
            index_where=FeeObligation.fee_structure_id.is_not(None),
        )
        .returning(FeeObligation.id)
    )
    inserted_id = session.execute(statement).scalar_one_or_none()
    if inserted_id is None:
        return None
    if not isinstance(inserted_id, uuid.UUID):
        raise AppError(500, "materialization_failed", "The obligation could not be created.")
    return inserted_id


def _record_materialized_audit(
    session: Session,
    *,
    structure: FeeStructure,
    period: FeePeriod,
    obligation_id: uuid.UUID,
    actor: AuthenticatedUser,
    operation_id: uuid.UUID,
    trigger: str,
) -> None:
    record_audit_event(
        session,
        workspace_id=structure.workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="fee_obligation.materialized",
        entity_type="fee_obligation",
        entity_id=obligation_id,
        after_state={
            "fee_structure_id": str(structure.id),
            "period_start": period.period_start.isoformat(),
            "period_end": period.period_end.isoformat(),
            "due_date": period.due_date.isoformat(),
            "amount_paise": structure.amount_paise,
            "lifecycle_status": "active",
        },
        metadata={
            "period_policy_version": PERIOD_POLICY_VERSION,
            "trigger": trigger,
            "operation_id": str(operation_id),
        },
    )


def _empty_result(
    *,
    workspace_timezone: str,
    operation_id: uuid.UUID,
    skipped_reason: str | None,
) -> MaterializationResult:
    return MaterializationResult(
        policy_version=PERIOD_POLICY_VERSION,
        workspace_timezone=workspace_timezone,
        operation_id=operation_id,
        skipped_reason=skipped_reason,
        inserted=[],
        existing=[],
        overlaps=[],
        partial_periods=[],
    )


def materialize_fee_obligations(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    workspace_timezone: str,
    actor: AuthenticatedUser,
    actor_role: str,
    fee_structure_id: uuid.UUID,
    now: datetime | None = None,
    trigger: str = "user_api",
) -> MaterializationResult:
    require_capability(actor_role, Capability.MANAGE_FEES)

    zone = _workspace_zone(workspace_timezone)
    as_of_date = _workspace_local_date(zone, now)
    operation_id = uuid.uuid4()

    structure = _fee_structure_for_update(session, workspace_id, fee_structure_id)
    if not structure.is_active:
        return _empty_result(
            workspace_timezone=workspace_timezone,
            operation_id=operation_id,
            skipped_reason="inactive",
        )
    if structure.cadence == "custom":
        return _empty_result(
            workspace_timezone=workspace_timezone,
            operation_id=operation_id,
            skipped_reason="custom",
        )

    activation_date = _latest_activation_date(
        session,
        workspace_id=workspace_id,
        fee_structure_id=structure.id,
        zone=zone,
    )
    effective_start = structure.start_date
    if activation_date is not None and activation_date > effective_start:
        effective_start = activation_date

    try:
        period_calculation = calculate_periods(
            cadence=structure.cadence,
            start_date=effective_start,
            end_date=structure.end_date,
            due_day=structure.due_day,
            as_of_date=as_of_date,
        )
    except ValueError as exc:
        raise AppError(
            500,
            "invalid_fee_structure",
            "The fee structure recurrence values are invalid.",
        ) from exc
    candidate_periods = period_calculation.periods

    existing_rows = _existing_obligations(
        session,
        workspace_id=workspace_id,
        fee_structure_id=structure.id,
    )
    inserted: list[InsertedObligation] = []
    existing: list[ExistingObligation] = []
    overlaps: list[OverlapConflict] = []

    for period in candidate_periods:
        exact = next((row for row in existing_rows if _is_exact(row, period)), None)
        if exact is not None:
            existing.append(_to_existing(exact))
            continue

        conflicts = [row for row in existing_rows if _overlaps(row, period)]
        if conflicts:
            overlaps.append(
                OverlapConflict(
                    candidate=period,
                    existing=[_to_existing(row) for row in conflicts],
                )
            )
            continue

        obligation_id = _insert_obligation(session, structure=structure, period=period)
        if obligation_id is None:
            # The row lock normally makes this unreachable. The unique index is
            # still the final guarantee, so classify a conflict as existing.
            conflicting = next(
                (
                    row
                    for row in _existing_obligations(
                        session,
                        workspace_id=workspace_id,
                        fee_structure_id=structure.id,
                    )
                    if _is_exact(row, period)
                ),
                None,
            )
            if conflicting is None:
                raise AppError(
                    409,
                    "materialization_conflict",
                    "The obligation conflicts with an existing record.",
                )
            existing_rows.append(conflicting)
            existing.append(_to_existing(conflicting))
            continue

        _record_materialized_audit(
            session,
            structure=structure,
            period=period,
            obligation_id=obligation_id,
            actor=actor,
            operation_id=operation_id,
            trigger=trigger,
        )
        inserted.append(
            InsertedObligation(
                id=obligation_id,
                fee_structure_id=structure.id,
                student_id=structure.student_id,
                period_start=period.period_start,
                period_end=period.period_end,
                due_date=period.due_date,
                amount_paise=structure.amount_paise,
                lifecycle_status="active",
            )
        )

    return MaterializationResult(
        policy_version=PERIOD_POLICY_VERSION,
        workspace_timezone=workspace_timezone,
        operation_id=operation_id,
        skipped_reason=None,
        inserted=inserted,
        existing=existing,
        overlaps=overlaps,
        partial_periods=period_calculation.partial_periods,
    )
