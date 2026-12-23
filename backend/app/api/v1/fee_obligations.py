from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_database
from app.api.v1.obligation_schemas import (
    FeeObligationListResponse,
    FeeObligationResponse,
    ObligationLifecycleFilter,
    ObligationReasonRequest,
    ObligationSettlementFilter,
    ObligationStudentStatusFilter,
)
from app.auth.dependencies import CurrentUser
from app.auth.types import AuthenticatedUser
from app.db.context import user_transaction
from app.db.database import Database
from app.domain.enums import Capability
from app.domain.fees.obligation_lifecycle import (
    cancel_fee_obligation,
    waive_fee_obligation,
)
from app.domain.fees.obligation_queries import (
    get_obligation,
    list_obligations,
)
from app.domain.identity.service import WorkspaceAccess, require_workspace_access

router = APIRouter(
    prefix="/workspaces/{workspace_id}/fee-obligations",
    tags=["fee-obligations"],
)


@dataclass(frozen=True, slots=True)
class ObligationRequestContext:
    access: WorkspaceAccess
    user: AuthenticatedUser
    session: Session

    @property
    def workspace_id(self) -> uuid.UUID:
        return self.access.workspace.id


def _obligation_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Database,
    capability: Capability,
) -> Iterator[ObligationRequestContext]:
    with user_transaction(database, user.user_id) as session:
        access = require_workspace_access(
            session,
            user.user_id,
            workspace_id,
            capability,
        )
        yield ObligationRequestContext(access=access, user=user, session=session)


def get_obligations_read_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[ObligationRequestContext]:
    yield from _obligation_context(
        workspace_id,
        user,
        database,
        Capability.VIEW_WORKSPACE,
    )


def get_obligations_write_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[ObligationRequestContext]:
    yield from _obligation_context(
        workspace_id,
        user,
        database,
        Capability.MANAGE_FEES,
    )


@router.get("", response_model=FeeObligationListResponse)
def list_fee_obligations_endpoint(
    context: Annotated[ObligationRequestContext, Depends(get_obligations_read_context)],
    student_id: Annotated[uuid.UUID | None, Query()] = None,
    lifecycle_status: Annotated[ObligationLifecycleFilter, Query()] = "all",
    settlement_status: Annotated[ObligationSettlementFilter, Query()] = "all",
    due_from: Annotated[date | None, Query()] = None,
    due_to: Annotated[date | None, Query()] = None,
    student_status: Annotated[ObligationStudentStatusFilter, Query()] = "all",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> FeeObligationListResponse:
    page_result = list_obligations(
        context.session,
        context.workspace_id,
        student_id=student_id,
        lifecycle_status=None if lifecycle_status == "all" else lifecycle_status,
        settlement_status=None if settlement_status == "all" else settlement_status,
        due_from=due_from,
        due_to=due_to,
        student_status=None if student_status == "all" else student_status,
        page=page,
        page_size=page_size,
    )
    return FeeObligationListResponse(
        obligations=[
            FeeObligationResponse.model_validate(item) for item in page_result.obligations
        ],
        total=page_result.total,
        page=page_result.page,
        page_size=page_result.page_size,
        total_pages=page_result.total_pages,
    )


@router.get("/{obligation_id}", response_model=FeeObligationResponse)
def get_fee_obligation_endpoint(
    obligation_id: uuid.UUID,
    context: Annotated[ObligationRequestContext, Depends(get_obligations_read_context)],
) -> FeeObligationResponse:
    return FeeObligationResponse.model_validate(
        get_obligation(context.session, context.workspace_id, obligation_id)
    )


@router.post("/{obligation_id}/waive", response_model=FeeObligationResponse)
def waive_fee_obligation_endpoint(
    obligation_id: uuid.UUID,
    payload: ObligationReasonRequest,
    context: Annotated[ObligationRequestContext, Depends(get_obligations_write_context)],
) -> FeeObligationResponse:
    waive_fee_obligation(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.access.role.value,
        obligation_id=obligation_id,
        reason=payload.reason,
    )
    return FeeObligationResponse.model_validate(
        get_obligation(context.session, context.workspace_id, obligation_id)
    )


@router.post("/{obligation_id}/cancel", response_model=FeeObligationResponse)
def cancel_fee_obligation_endpoint(
    obligation_id: uuid.UUID,
    payload: ObligationReasonRequest,
    context: Annotated[ObligationRequestContext, Depends(get_obligations_write_context)],
) -> FeeObligationResponse:
    cancel_fee_obligation(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.access.role.value,
        obligation_id=obligation_id,
        reason=payload.reason,
    )
    return FeeObligationResponse.model_validate(
        get_obligation(context.session, context.workspace_id, obligation_id)
    )
