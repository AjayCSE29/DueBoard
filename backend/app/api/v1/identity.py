from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_database
from app.api.v1.identity_schemas import (
    MeResponse,
    WorkspaceCreateRequest,
    WorkspaceDetailResponse,
    WorkspaceListResponse,
    WorkspaceMemberCreateRequest,
    WorkspaceMemberListResponse,
    WorkspaceMemberResponse,
    WorkspaceMemberUpdateRequest,
    WorkspaceSummary,
)
from app.auth.dependencies import CurrentUser
from app.db.context import user_transaction
from app.db.database import Database
from app.domain.enums import Capability, WorkspaceRole
from app.domain.identity.models import WorkspaceMember
from app.domain.identity.service import (
    WorkspaceAccess,
    add_workspace_member,
    change_workspace_member_role,
    create_workspace,
    list_memberships,
    list_workspace_members,
    remove_workspace_member,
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


@dataclass(frozen=True, slots=True)
class WorkspaceResourceContext:
    access: WorkspaceAccess
    session: Session


def _workspace_context(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Database,
    capability: Capability,
) -> Iterator[WorkspaceResourceContext]:
    with user_transaction(database, user.user_id) as session:
        access = require_workspace_access(session, user.user_id, workspace_id, capability)
        yield WorkspaceResourceContext(access=access, session=session)


def get_members_view_access(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[WorkspaceResourceContext]:
    yield from _workspace_context(workspace_id, user, database, Capability.VIEW_MEMBERS)


def get_members_manage_access(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[WorkspaceResourceContext]:
    yield from _workspace_context(workspace_id, user, database, Capability.MANAGE_MEMBERS)


def _member_response(member: WorkspaceMember) -> WorkspaceMemberResponse:
    return WorkspaceMemberResponse(
        id=member.id,
        user_id=member.user_id,
        role=WorkspaceRole(member.role),
        created_at=member.created_at,
    )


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


@router.get(
    "/workspaces/{workspace_id}/members",
    response_model=WorkspaceMemberListResponse,
)
def list_members(
    context: Annotated[WorkspaceResourceContext, Depends(get_members_view_access)],
) -> WorkspaceMemberListResponse:
    members = list_workspace_members(
        context.session,
        context.access.workspace.id,
        context.access.role,
    )
    return WorkspaceMemberListResponse(members=[_member_response(member) for member in members])


@router.post(
    "/workspaces/{workspace_id}/members",
    response_model=WorkspaceMemberResponse,
    status_code=201,
)
def add_member(
    payload: WorkspaceMemberCreateRequest,
    context: Annotated[WorkspaceResourceContext, Depends(get_members_manage_access)],
    user: CurrentUser,
) -> WorkspaceMemberResponse:
    member = add_workspace_member(
        context.session,
        workspace_id=context.access.workspace.id,
        actor=user,
        actor_role=context.access.role,
        target_user_id=payload.user_id,
        role=payload.role,
    )
    return _member_response(member)


@router.patch(
    "/workspaces/{workspace_id}/members/{member_id}",
    response_model=WorkspaceMemberResponse,
)
def update_member(
    member_id: uuid.UUID,
    payload: WorkspaceMemberUpdateRequest,
    context: Annotated[WorkspaceResourceContext, Depends(get_members_manage_access)],
    user: CurrentUser,
) -> WorkspaceMemberResponse:
    member = change_workspace_member_role(
        context.session,
        workspace_id=context.access.workspace.id,
        actor=user,
        actor_role=context.access.role,
        member_id=member_id,
        new_role=payload.role,
    )
    return _member_response(member)


@router.delete(
    "/workspaces/{workspace_id}/members/{member_id}",
    status_code=204,
    response_class=Response,
)
def delete_member(
    member_id: uuid.UUID,
    context: Annotated[WorkspaceResourceContext, Depends(get_members_manage_access)],
    user: CurrentUser,
) -> Response:
    remove_workspace_member(
        context.session,
        workspace_id=context.access.workspace.id,
        actor=user,
        actor_role=context.access.role,
        member_id=member_id,
    )
    return Response(status_code=204)
