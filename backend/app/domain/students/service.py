from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.domain.audit.service import record_audit_event
from app.domain.enums import ActorType, Capability, StudentStatus
from app.domain.identity.capabilities import require_capability
from app.domain.students.models import Student

_ALLOWED_UPDATE_FIELDS = frozenset(
    {"display_name", "contact_phone", "contact_email", "guardian_name", "notes"}
)
_MAX_SQL_OFFSET = 2**63 - 1


@dataclass(frozen=True, slots=True)
class StudentPage:
    students: list[Student]
    total: int
    page: int
    page_size: int
    total_pages: int


def _clean_required(value: str | None, *, field: str) -> str:
    if value is None:
        raise AppError(422, "validation_error", f"{field} is required.")
    cleaned = value.strip()
    if not cleaned:
        raise AppError(422, "validation_error", f"{field} is required.")
    return cleaned


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _student_or_404(
    session: Session,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Student:
    statement = select(Student).where(
        Student.workspace_id == workspace_id,
        Student.id == student_id,
    )
    if for_update:
        statement = statement.with_for_update()
    student = session.scalar(statement)
    if student is None:
        raise AppError(404, "student_not_found", "The student was not found.")
    return student


def list_students(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    search: str | None = None,
    status: StudentStatus | None = StudentStatus.ACTIVE,
    page: int = 1,
    page_size: int = 25,
) -> StudentPage:
    if page < 1:
        raise AppError(422, "validation_error", "Page must be at least 1.")
    if page_size < 1 or page_size > 100:
        raise AppError(422, "validation_error", "Page size must be between 1 and 100.")
    if page > 1 and (page - 1) > _MAX_SQL_OFFSET // page_size:
        raise AppError(422, "validation_error", "Page is too large.")
    offset = (page - 1) * page_size

    conditions: list[ColumnElement[bool]] = [Student.workspace_id == workspace_id]
    if status is not None:
        conditions.append(Student.status == status.value)
    if search:
        term = search.strip()
        if term:
            conditions.append(Student.display_name.ilike(f"%{_escape_like(term)}%", escape="\\"))

    total = int(session.scalar(select(func.count()).select_from(Student).where(*conditions)) or 0)
    students = list(
        session.scalars(
            select(Student)
            .where(*conditions)
            .order_by(func.lower(Student.display_name), Student.id)
            .limit(page_size)
            .offset(offset)
        ).all()
    )
    total_pages = (total + page_size - 1) // page_size if total else 0
    return StudentPage(
        students=students,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_student(
    session: Session,
    workspace_id: uuid.UUID,
    student_id: uuid.UUID,
) -> Student:
    return _student_or_404(session, workspace_id, student_id)


def create_student(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    display_name: str,
    contact_phone: str | None = None,
    contact_email: str | None = None,
    guardian_name: str | None = None,
    notes: str | None = None,
) -> Student:
    require_capability(actor_role, Capability.MANAGE_STUDENTS)

    cleaned_name = _clean_required(display_name, field="display_name")
    cleaned_phone = _clean_optional(contact_phone)
    cleaned_email = _clean_optional(contact_email)
    cleaned_guardian = _clean_optional(guardian_name)
    cleaned_notes = _clean_optional(notes)

    student = Student(
        workspace_id=workspace_id,
        display_name=cleaned_name,
        status=StudentStatus.ACTIVE.value,
        contact_phone=cleaned_phone,
        contact_email=cleaned_email,
        guardian_name=cleaned_guardian,
        notes=cleaned_notes,
        archived_at=None,
    )
    session.add(student)
    session.flush()

    fields = ["display_name"]
    for field, value in (
        ("contact_phone", cleaned_phone),
        ("contact_email", cleaned_email),
        ("guardian_name", cleaned_guardian),
        ("notes", cleaned_notes),
    ):
        if value is not None:
            fields.append(field)

    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="student.created",
        entity_type="student",
        entity_id=student.id,
        metadata={"fields": sorted(fields)},
    )
    return student


def update_student(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    student_id: uuid.UUID,
    updates: Mapping[str, str | None],
) -> Student:
    require_capability(actor_role, Capability.MANAGE_STUDENTS)

    unknown = set(updates) - _ALLOWED_UPDATE_FIELDS
    if unknown:
        raise AppError(422, "validation_error", "The request contains unsupported student fields.")

    student = _student_or_404(session, workspace_id, student_id)
    changed_fields: list[str] = []

    for field, raw_value in updates.items():
        if field == "display_name":
            value: str | None = _clean_required(raw_value, field="display_name")
        else:
            value = _clean_optional(raw_value)

        if getattr(student, field) != value:
            setattr(student, field, value)
            changed_fields.append(field)

    if not changed_fields:
        return student

    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="student.updated",
        entity_type="student",
        entity_id=student.id,
        metadata={"changed_fields": sorted(changed_fields)},
    )
    return student


def archive_student(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    student_id: uuid.UUID,
) -> Student:
    require_capability(actor_role, Capability.MANAGE_STUDENTS)

    student = _student_or_404(session, workspace_id, student_id, for_update=True)
    if student.status == StudentStatus.ARCHIVED.value:
        return student

    student.status = StudentStatus.ARCHIVED.value
    student.archived_at = datetime.now(UTC)
    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="student.archived",
        entity_type="student",
        entity_id=student.id,
        before_state={"status": StudentStatus.ACTIVE.value},
        after_state={"status": StudentStatus.ARCHIVED.value},
    )
    return student


def restore_student(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    student_id: uuid.UUID,
) -> Student:
    require_capability(actor_role, Capability.MANAGE_STUDENTS)

    student = _student_or_404(session, workspace_id, student_id, for_update=True)
    if student.status == StudentStatus.ACTIVE.value:
        return student

    student.status = StudentStatus.ACTIVE.value
    student.archived_at = None
    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="student.restored",
        entity_type="student",
        entity_id=student.id,
        before_state={"status": StudentStatus.ARCHIVED.value},
        after_state={"status": StudentStatus.ACTIVE.value},
    )
    return student
