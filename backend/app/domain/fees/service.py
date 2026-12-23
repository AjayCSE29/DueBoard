from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import cast

from sqlalchemy import ColumnElement, func, select, text
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.domain.audit.service import record_audit_event
from app.domain.enums import ActorType, Capability
from app.domain.fees.models import FeeStructure
from app.domain.identity.capabilities import require_capability
from app.domain.students.models import Student

_ALLOWED_UPDATE_FIELDS = frozenset({"amount_paise", "cadence", "due_day", "start_date", "end_date"})
_CREATE_FIELDS = ("amount_paise", "cadence", "due_day", "end_date", "start_date")
_CADENCES = frozenset({"monthly", "quarterly", "custom"})
_BIGINT_MAX = 2**63 - 1
_MAX_SQL_OFFSET = 2**63 - 1


@dataclass(frozen=True, slots=True)
class FeeStructurePage:
    structures: list[FeeStructure]
    total: int
    page: int
    page_size: int
    total_pages: int


def _coerce_int(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AppError(422, "validation_error", f"{field} must be an integer.")
    return value


def _coerce_date(value: object) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise AppError(422, "validation_error", "Dates must be valid ISO calendar dates.")
    return value


def _coerce_cadence(value: object) -> str:
    if not isinstance(value, str) or value not in _CADENCES:
        raise AppError(422, "validation_error", "Choose a supported fee cadence.")
    return str(value)


def _normalize_updates(updates: Mapping[str, object]) -> dict[str, object]:
    unknown = set(updates) - _ALLOWED_UPDATE_FIELDS
    if unknown:
        raise AppError(
            422,
            "validation_error",
            "The request contains unsupported fee structure fields.",
        )
    normalized: dict[str, object] = {}
    for field, value in updates.items():
        if field == "end_date":
            normalized[field] = None if value is None else _coerce_date(value)
        elif field == "start_date":
            normalized[field] = _coerce_date(value)
        elif field == "amount_paise":
            normalized[field] = _coerce_int(value, field="amount_paise")
        elif field == "due_day":
            normalized[field] = _coerce_int(value, field="due_day")
        else:
            normalized[field] = _coerce_cadence(value)
    return normalized


def _validate_values(
    *,
    amount_paise: int,
    cadence: str,
    due_day: int,
    start_date: date,
    end_date: date | None,
) -> None:
    if amount_paise <= 0 or amount_paise > _BIGINT_MAX:
        raise AppError(
            422,
            "validation_error",
            "amount_paise must be a positive integer within the BIGINT range.",
        )
    if cadence not in _CADENCES:
        raise AppError(422, "validation_error", "Choose a supported fee cadence.")
    if due_day < 1 or due_day > 28:
        raise AppError(422, "validation_error", "due_day must be between 1 and 28.")
    if end_date is not None and end_date < start_date:
        raise AppError(422, "validation_error", "end_date cannot be before start_date.")


def _serialize(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _structure_state(structure: FeeStructure) -> dict[str, object]:
    return {
        "amount_paise": structure.amount_paise,
        "cadence": structure.cadence,
        "due_day": structure.due_day,
        "start_date": structure.start_date.isoformat(),
        "end_date": structure.end_date.isoformat() if structure.end_date else None,
        "is_active": structure.is_active,
    }


def _fee_structure_or_404(
    session: Session,
    workspace_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> FeeStructure:
    statement = select(FeeStructure).where(
        FeeStructure.workspace_id == workspace_id,
        FeeStructure.id == fee_structure_id,
    )
    if for_update:
        statement = statement.with_for_update()
    structure = session.scalar(statement)
    if structure is None:
        raise AppError(404, "fee_structure_not_found", "The fee structure was not found.")
    return structure


def _student_or_422(session: Session, workspace_id: uuid.UUID, student_id: uuid.UUID) -> None:
    exists = session.scalar(
        select(Student.id).where(
            Student.workspace_id == workspace_id,
            Student.id == student_id,
        )
    )
    if exists is None:
        raise AppError(
            422,
            "validation_error",
            "The student was not found in this workspace.",
        )


def list_fee_structures(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    student_id: uuid.UUID | None = None,
    is_active: bool | None = True,
    page: int = 1,
    page_size: int = 25,
) -> FeeStructurePage:
    if page < 1:
        raise AppError(422, "validation_error", "Page must be at least 1.")
    if page_size < 1 or page_size > 100:
        raise AppError(422, "validation_error", "Page size must be between 1 and 100.")
    if page > 1 and (page - 1) > _MAX_SQL_OFFSET // page_size:
        raise AppError(422, "validation_error", "Page is too large.")
    offset = (page - 1) * page_size

    conditions: list[ColumnElement[bool]] = [FeeStructure.workspace_id == workspace_id]
    if student_id is not None:
        conditions.append(FeeStructure.student_id == student_id)
    if is_active is not None:
        conditions.append(FeeStructure.is_active.is_(is_active))

    total = int(
        session.scalar(select(func.count()).select_from(FeeStructure).where(*conditions)) or 0
    )
    structures = list(
        session.scalars(
            select(FeeStructure)
            .where(*conditions)
            .order_by(FeeStructure.created_at, FeeStructure.id)
            .limit(page_size)
            .offset(offset)
        ).all()
    )
    total_pages = (total + page_size - 1) // page_size if total else 0
    return FeeStructurePage(
        structures=structures,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_fee_structure(
    session: Session,
    workspace_id: uuid.UUID,
    fee_structure_id: uuid.UUID,
) -> FeeStructure:
    return _fee_structure_or_404(session, workspace_id, fee_structure_id)


def create_fee_structure(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    student_id: uuid.UUID,
    amount_paise: int,
    cadence: str,
    due_day: int,
    start_date: date,
    end_date: date | None = None,
) -> FeeStructure:
    require_capability(actor_role, Capability.MANAGE_FEES)
    _student_or_422(session, workspace_id, student_id)

    cadence_value = str(cadence)
    _validate_values(
        amount_paise=amount_paise,
        cadence=cadence_value,
        due_day=due_day,
        start_date=start_date,
        end_date=end_date,
    )

    structure = FeeStructure(
        workspace_id=workspace_id,
        student_id=student_id,
        amount_paise=amount_paise,
        cadence=cadence_value,
        due_day=due_day,
        start_date=start_date,
        end_date=end_date,
        is_active=True,
    )
    session.add(structure)
    session.flush()

    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="fee_structure.created",
        entity_type="fee_structure",
        entity_id=structure.id,
        after_state=_structure_state(structure),
        metadata={"fields": list(_CREATE_FIELDS)},
    )
    return structure


def update_fee_structure(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    fee_structure_id: uuid.UUID,
    updates: Mapping[str, object],
) -> FeeStructure:
    require_capability(actor_role, Capability.MANAGE_FEES)

    normalized = _normalize_updates(updates)
    structure = _fee_structure_or_404(
        session,
        workspace_id,
        fee_structure_id,
        for_update=True,
    )

    new_amount = cast(int, normalized.get("amount_paise", structure.amount_paise))
    new_cadence = cast(str, normalized.get("cadence", structure.cadence))
    new_due_day = cast(int, normalized.get("due_day", structure.due_day))
    new_start = cast(date, normalized.get("start_date", structure.start_date))
    new_end = cast(date | None, normalized.get("end_date", structure.end_date))
    _validate_values(
        amount_paise=new_amount,
        cadence=new_cadence,
        due_day=new_due_day,
        start_date=new_start,
        end_date=new_end,
    )

    changed_fields: list[str] = []
    before_state: dict[str, object] = {}
    after_state: dict[str, object] = {}
    for field in sorted(normalized):
        current = getattr(structure, field)
        value = normalized[field]
        if current == value:
            continue
        before_state[field] = _serialize(current)
        setattr(structure, field, value)
        after_state[field] = _serialize(value)
        changed_fields.append(field)

    if not changed_fields:
        return structure

    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="fee_structure.updated",
        entity_type="fee_structure",
        entity_id=structure.id,
        before_state=before_state,
        after_state=after_state,
        metadata={"changed_fields": sorted(changed_fields)},
    )
    return structure


def _database_clock_timestamp(session: Session) -> datetime:
    value = session.scalar(text("SELECT clock_timestamp()"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise AppError(500, "database_clock_unavailable", "The database clock is unavailable.")
    return value


def _set_active(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    fee_structure_id: uuid.UUID,
    is_active: bool,
    action: str,
) -> FeeStructure:
    require_capability(actor_role, Capability.MANAGE_FEES)

    structure = _fee_structure_or_404(
        session,
        workspace_id,
        fee_structure_id,
        for_update=True,
    )
    if structure.is_active is is_active:
        return structure

    previous = structure.is_active
    structure.is_active = is_active
    session.flush()
    activation_created_at = _database_clock_timestamp(session) if is_active else None
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action=action,
        entity_type="fee_structure",
        entity_id=structure.id,
        before_state={"is_active": previous},
        after_state={"is_active": is_active},
        created_at=activation_created_at,
    )
    return structure


def activate_fee_structure(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    fee_structure_id: uuid.UUID,
) -> FeeStructure:
    return _set_active(
        session,
        workspace_id=workspace_id,
        actor=actor,
        actor_role=actor_role,
        fee_structure_id=fee_structure_id,
        is_active=True,
        action="fee_structure.activated",
    )


def deactivate_fee_structure(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    fee_structure_id: uuid.UUID,
) -> FeeStructure:
    return _set_active(
        session,
        workspace_id=workspace_id,
        actor=actor,
        actor_role=actor_role,
        fee_structure_id=fee_structure_id,
        is_active=False,
        action="fee_structure.deactivated",
    )
