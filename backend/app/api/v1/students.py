from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_database
from app.api.v1.student_schemas import (
    StudentCreateRequest,
    StudentListResponse,
    StudentListStatus,
    StudentResponse,
    StudentUpdateRequest,
)
from app.auth.dependencies import CurrentUser
from app.auth.types import AuthenticatedUser
from app.db.context import user_transaction
from app.db.database import Database
from app.domain.enums import Capability, StudentStatus
from app.domain.identity.service import WorkspaceAccess, require_workspace_access
from app.domain.students.models import Student
from app.domain.students.service import (
    archive_student,
    create_student,
    get_student,
    list_students,
    restore_student,
    update_student,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/students", tags=["students"])


@dataclass(frozen=True, slots=True)
class StudentRequestContext:
    access: WorkspaceAccess
    user: AuthenticatedUser
    session: Session

    @property
    def workspace_id(self) -> uuid.UUID:
        return self.access.workspace.id

    @property
    def role(self) -> str:
        return self.access.role.value


def _student_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Database,
    capability: Capability,
) -> Iterator[StudentRequestContext]:
    with user_transaction(database, user.user_id) as session:
        access = require_workspace_access(session, user.user_id, workspace_id, capability)
        yield StudentRequestContext(access=access, user=user, session=session)


def get_students_read_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[StudentRequestContext]:
    yield from _student_context(workspace_id, user, database, Capability.VIEW_WORKSPACE)


def get_students_write_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[StudentRequestContext]:
    yield from _student_context(workspace_id, user, database, Capability.MANAGE_STUDENTS)


def _student_response(student: Student) -> StudentResponse:
    return StudentResponse.model_validate(student)


@router.get("", response_model=StudentListResponse)
def list_students_endpoint(
    context: Annotated[StudentRequestContext, Depends(get_students_read_context)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: Annotated[StudentListStatus, Query()] = "active",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> StudentListResponse:
    page_result = list_students(
        context.session,
        context.workspace_id,
        search=search,
        status=None if status == "all" else StudentStatus(status),
        page=page,
        page_size=page_size,
    )
    return StudentListResponse(
        students=[_student_response(student) for student in page_result.students],
        total=page_result.total,
        page=page_result.page,
        page_size=page_result.page_size,
        total_pages=page_result.total_pages,
    )


@router.get("/{student_id}", response_model=StudentResponse)
def get_student_endpoint(
    student_id: uuid.UUID,
    context: Annotated[StudentRequestContext, Depends(get_students_read_context)],
) -> StudentResponse:
    return _student_response(get_student(context.session, context.workspace_id, student_id))


@router.post("", response_model=StudentResponse, status_code=201)
def create_student_endpoint(
    payload: StudentCreateRequest,
    context: Annotated[StudentRequestContext, Depends(get_students_write_context)],
) -> StudentResponse:
    student = create_student(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        display_name=payload.display_name,
        contact_phone=payload.contact_phone,
        contact_email=payload.contact_email,
        guardian_name=payload.guardian_name,
        notes=payload.notes,
    )
    context.session.refresh(student)
    return _student_response(student)


@router.patch("/{student_id}", response_model=StudentResponse)
def update_student_endpoint(
    student_id: uuid.UUID,
    payload: StudentUpdateRequest,
    context: Annotated[StudentRequestContext, Depends(get_students_write_context)],
) -> StudentResponse:
    updates: dict[str, str | None] = payload.model_dump(exclude_unset=True)
    student = update_student(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        student_id=student_id,
        updates=updates,
    )
    context.session.refresh(student)
    return _student_response(student)


@router.post("/{student_id}/archive", response_model=StudentResponse)
def archive_student_endpoint(
    student_id: uuid.UUID,
    context: Annotated[StudentRequestContext, Depends(get_students_write_context)],
) -> StudentResponse:
    student = archive_student(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        student_id=student_id,
    )
    context.session.refresh(student)
    return _student_response(student)


@router.post("/{student_id}/restore", response_model=StudentResponse)
def restore_student_endpoint(
    student_id: uuid.UUID,
    context: Annotated[StudentRequestContext, Depends(get_students_write_context)],
) -> StudentResponse:
    student = restore_student(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        student_id=student_id,
    )
    context.session.refresh(student)
    return _student_response(student)
