from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_database
from app.api.v1.fee_schemas import (
    FeeObligationMaterializationResponse,
    FeeStructureCreateRequest,
    FeeStructureListResponse,
    FeeStructureListStatus,
    FeeStructureResponse,
    FeeStructureUpdateRequest,
    MaterializationCandidateResponse,
    MaterializationExistingPeriodResponse,
    MaterializationOverlapResponse,
    MaterializationPartialPeriodResponse,
    MaterializationSkippedReason,
    MaterializationSummaryResponse,
    MaterializedObligationResponse,
)
from app.auth.dependencies import CurrentUser
from app.auth.types import AuthenticatedUser
from app.db.context import user_transaction
from app.db.database import Database
from app.domain.enums import Capability
from app.domain.fees.materialization import (
    MaterializationResult,
    materialize_fee_obligations,
)
from app.domain.fees.models import FeeStructure
from app.domain.fees.service import (
    activate_fee_structure,
    create_fee_structure,
    deactivate_fee_structure,
    get_fee_structure,
    list_fee_structures,
    update_fee_structure,
)
from app.domain.identity.service import WorkspaceAccess, require_workspace_access

router = APIRouter(
    prefix="/workspaces/{workspace_id}/fee-structures",
    tags=["fee-structures"],
)


@dataclass(frozen=True, slots=True)
class FeeStructureRequestContext:
    access: WorkspaceAccess
    user: AuthenticatedUser
    session: Session

    @property
    def workspace_id(self) -> uuid.UUID:
        return self.access.workspace.id

    @property
    def role(self) -> str:
        return self.access.role.value


def _fee_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Database,
    capability: Capability,
) -> Iterator[FeeStructureRequestContext]:
    with user_transaction(database, user.user_id) as session:
        access = require_workspace_access(session, user.user_id, workspace_id, capability)
        yield FeeStructureRequestContext(access=access, user=user, session=session)


def get_fee_structures_read_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[FeeStructureRequestContext]:
    yield from _fee_context(workspace_id, user, database, Capability.VIEW_WORKSPACE)


def get_fee_structures_write_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[FeeStructureRequestContext]:
    yield from _fee_context(workspace_id, user, database, Capability.MANAGE_FEES)


def _fee_structure_response(structure: FeeStructure) -> FeeStructureResponse:
    return FeeStructureResponse.model_validate(structure)


@router.get("", response_model=FeeStructureListResponse)
def list_fee_structures_endpoint(
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_read_context)],
    student_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[FeeStructureListStatus, Query()] = "active",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> FeeStructureListResponse:
    is_active = None if status == "all" else status == "active"
    page_result = list_fee_structures(
        context.session,
        context.workspace_id,
        student_id=student_id,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )
    return FeeStructureListResponse(
        fee_structures=[_fee_structure_response(structure) for structure in page_result.structures],
        total=page_result.total,
        page=page_result.page,
        page_size=page_result.page_size,
        total_pages=page_result.total_pages,
    )


@router.get("/{fee_structure_id}", response_model=FeeStructureResponse)
def get_fee_structure_endpoint(
    fee_structure_id: uuid.UUID,
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_read_context)],
) -> FeeStructureResponse:
    return _fee_structure_response(
        get_fee_structure(context.session, context.workspace_id, fee_structure_id)
    )


@router.post("", response_model=FeeStructureResponse, status_code=201)
def create_fee_structure_endpoint(
    payload: FeeStructureCreateRequest,
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_write_context)],
) -> FeeStructureResponse:
    structure = create_fee_structure(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        student_id=payload.student_id,
        amount_paise=payload.amount_paise,
        cadence=payload.cadence.value,
        due_day=payload.due_day,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    context.session.refresh(structure)
    return _fee_structure_response(structure)


@router.patch("/{fee_structure_id}", response_model=FeeStructureResponse)
def update_fee_structure_endpoint(
    fee_structure_id: uuid.UUID,
    payload: FeeStructureUpdateRequest,
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_write_context)],
) -> FeeStructureResponse:
    updates = payload.model_dump(exclude_unset=True)
    structure = update_fee_structure(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        fee_structure_id=fee_structure_id,
        updates=updates,
    )
    context.session.refresh(structure)
    return _fee_structure_response(structure)


@router.post("/{fee_structure_id}/activate", response_model=FeeStructureResponse)
def activate_fee_structure_endpoint(
    fee_structure_id: uuid.UUID,
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_write_context)],
) -> FeeStructureResponse:
    structure = activate_fee_structure(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        fee_structure_id=fee_structure_id,
    )
    context.session.refresh(structure)
    return _fee_structure_response(structure)


@router.post("/{fee_structure_id}/deactivate", response_model=FeeStructureResponse)
def deactivate_fee_structure_endpoint(
    fee_structure_id: uuid.UUID,
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_write_context)],
) -> FeeStructureResponse:
    structure = deactivate_fee_structure(
        context.session,
        workspace_id=context.workspace_id,
        actor=context.user,
        actor_role=context.role,
        fee_structure_id=fee_structure_id,
    )
    context.session.refresh(structure)
    return _fee_structure_response(structure)


def _materialization_response(
    result: MaterializationResult,
) -> FeeObligationMaterializationResponse:
    return FeeObligationMaterializationResponse(
        policy_version=result.policy_version,
        workspace_timezone=result.workspace_timezone,
        operation_id=result.operation_id,
        skipped_reason=cast(MaterializationSkippedReason | None, result.skipped_reason),
        inserted_obligations=[
            MaterializedObligationResponse(
                id=item.id,
                fee_structure_id=item.fee_structure_id,
                student_id=item.student_id,
                period_start=item.period_start,
                period_end=item.period_end,
                due_date=item.due_date,
                amount_paise=item.amount_paise,
                lifecycle_status="active",
            )
            for item in result.inserted
        ],
        existing_periods=[
            MaterializationExistingPeriodResponse(
                id=item.id,
                period_start=item.period_start,
                period_end=item.period_end,
                due_date=item.due_date,
                amount_paise=item.amount_paise,
                lifecycle_status=item.lifecycle_status,
            )
            for item in result.existing
        ],
        overlapping_periods=[
            MaterializationOverlapResponse(
                candidate=MaterializationCandidateResponse(
                    period_start=overlap.candidate.period_start,
                    period_end=overlap.candidate.period_end,
                    due_date=overlap.candidate.due_date,
                ),
                conflicting_obligations=[
                    MaterializationExistingPeriodResponse(
                        id=item.id,
                        period_start=item.period_start,
                        period_end=item.period_end,
                        due_date=item.due_date,
                        amount_paise=item.amount_paise,
                        lifecycle_status=item.lifecycle_status,
                    )
                    for item in overlap.existing
                ],
            )
            for overlap in result.overlaps
        ],
        partial_periods=[
            MaterializationPartialPeriodResponse(
                period_start=item.period_start,
                period_end=item.period_end,
                reason=item.reason,
            )
            for item in result.partial_periods
        ],
        summary=MaterializationSummaryResponse(
            inserted=len(result.inserted),
            existing=len(result.existing),
            overlapping=len(result.overlaps),
        ),
    )


@router.post(
    "/{fee_structure_id}/materialize",
    response_model=FeeObligationMaterializationResponse,
)
def materialize_fee_obligations_endpoint(
    fee_structure_id: uuid.UUID,
    context: Annotated[FeeStructureRequestContext, Depends(get_fee_structures_write_context)],
) -> FeeObligationMaterializationResponse:
    result = materialize_fee_obligations(
        context.session,
        workspace_id=context.workspace_id,
        workspace_timezone=context.access.workspace.timezone,
        actor=context.user,
        actor_role=context.role,
        fee_structure_id=fee_structure_id,
    )
    return _materialization_response(result)
