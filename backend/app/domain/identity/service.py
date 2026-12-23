from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.db.context import set_workspace_context
from app.domain.enums import Capability, WorkspaceRole
from app.domain.identity.capabilities import require_capability
from app.domain.identity.models import Workspace, WorkspaceMember


@dataclass(frozen=True, slots=True)
class WorkspaceMembership:
    workspace_id: uuid.UUID
    name: str
    role: WorkspaceRole
    timezone: str
    currency: str
    is_demo: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WorkspaceAccess:
    workspace: Workspace
    role: WorkspaceRole


def list_memberships(session: Session, user_id: uuid.UUID) -> list[WorkspaceMembership]:
    rows = session.execute(
        select(WorkspaceMember, Workspace)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.name, Workspace.id)
    ).all()
    return [
        WorkspaceMembership(
            workspace_id=workspace.id,
            name=workspace.name,
            role=WorkspaceRole(membership.role),
            timezone=workspace.timezone,
            currency=workspace.currency,
            is_demo=workspace.is_demo,
            created_at=workspace.created_at,
        )
        for membership, workspace in rows
    ]


def require_workspace_access(
    session: Session,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID,
    capability: Capability = Capability.VIEW_WORKSPACE,
) -> WorkspaceAccess:
    membership = session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if membership is None:
        raise AppError(404, "workspace_not_found", "The workspace was not found.")

    set_workspace_context(session, workspace_id)
    workspace = session.get(Workspace, workspace_id)
    if workspace is None or workspace.is_demo:
        raise AppError(404, "workspace_not_found", "The workspace was not found.")

    require_capability(membership.role, capability)
    return WorkspaceAccess(workspace=workspace, role=WorkspaceRole(membership.role))


def create_workspace(
    session: Session,
    user: AuthenticatedUser,
    *,
    name: str,
    timezone: str,
) -> WorkspaceAccess:
    workspace = Workspace(
        name=name,
        timezone=timezone,
        currency="INR",
        is_demo=False,
        demo_seed_version=None,
        created_by=user.user_id,
    )
    session.add(workspace)
    session.flush()

    set_workspace_context(session, workspace.id)
    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=user.user_id,
        role=WorkspaceRole.OWNER.value,
    )
    session.add(membership)
    session.flush()
    return WorkspaceAccess(workspace=workspace, role=WorkspaceRole.OWNER)
