from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_database
from app.api.v1.identity_schemas import (
    MeResponse,
    WorkspaceCreateRequest,
    WorkspaceDetailResponse,
    WorkspaceListResponse,
    WorkspaceSummary,
)
from app.auth.dependencies import CurrentUser
from app.db.context import user_transaction
from app.db.database import Database
from app.domain.identity.service import (
    WorkspaceAccess,
    create_workspace,
    list_memberships,
    require_workspace_access,
)

router = APIRouter(tags=["identity"])


def get_workspace_access(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[WorkspaceAccess]:
    with user_transaction(database, user.user_id) as session:
        yield require_workspace_access(session, user.user_id, workspace_id)


@router.get("/me", response_model=MeResponse)
def me(user: CurrentUser) -> MeResponse:
    return MeResponse(user_id=user.user_id)


@router.get("/me/workspaces", response_model=WorkspaceListResponse)
def my_workspaces(
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> WorkspaceListResponse:
    with user_transaction(database, user.user_id) as session:
        memberships = list_memberships(session, user.user_id)
    return WorkspaceListResponse(
        workspaces=[
            WorkspaceSummary(
                id=membership.workspace_id,
                name=membership.name,
                role=membership.role,
                timezone=membership.timezone,
                currency=membership.currency,
                is_demo=membership.is_demo,
            )
            for membership in memberships
        ]
    )


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceDetailResponse)
def get_workspace(
    access: Annotated[WorkspaceAccess, Depends(get_workspace_access)],
) -> WorkspaceDetailResponse:
    return WorkspaceDetailResponse(
        id=access.workspace.id,
        name=access.workspace.name,
        role=access.role,
        timezone=access.workspace.timezone,
        currency=access.workspace.currency,
        is_demo=access.workspace.is_demo,
        created_at=access.workspace.created_at,
    )


@router.post(
    "/workspaces",
    response_model=WorkspaceDetailResponse,
    status_code=201,
)
def create_workspace_endpoint(
    payload: WorkspaceCreateRequest,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> WorkspaceDetailResponse:
    with user_transaction(database, user.user_id) as session:
        access = create_workspace(
            session,
            user,
            name=payload.name,
            timezone=payload.timezone,
        )
        session.refresh(access.workspace)
        return WorkspaceDetailResponse(
            id=access.workspace.id,
            name=access.workspace.name,
            role=access.role,
            timezone=access.workspace.timezone,
            currency=access.workspace.currency,
            is_demo=access.workspace.is_demo,
            created_at=access.workspace.created_at,
        )
