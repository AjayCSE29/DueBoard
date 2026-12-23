from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.db.context import set_workspace_context
from app.domain.audit.service import record_audit_event
from app.domain.enums import ActorType, Capability, WorkspaceRole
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


def list_workspace_members(
    session: Session,
    workspace_id: uuid.UUID,
    actor_role: str,
) -> list[WorkspaceMember]:
    require_capability(actor_role, Capability.VIEW_MEMBERS)
    return list(
        session.scalars(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at, WorkspaceMember.id)
        ).all()
    )


def _member_or_404(
    session: Session,
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
) -> WorkspaceMember:
    member = session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.id == member_id,
        )
    )
    if member is None:
        raise AppError(404, "member_not_found", "The workspace member was not found.")
    return member


def _owner_count(session: Session, workspace_id: uuid.UUID) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER.value,
            )
        )
        or 0
    )


def add_workspace_member(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    target_user_id: uuid.UUID,
    role: WorkspaceRole,
) -> WorkspaceMember:
    require_capability(actor_role, Capability.MANAGE_MEMBERS)
    existing = session.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if existing is not None:
        raise AppError(409, "member_exists", "This user is already a workspace member.")

    member = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=target_user_id,
        role=role.value,
    )
    try:
        with session.begin_nested():
            session.add(member)
            session.flush()
    except IntegrityError as exc:
        raise AppError(409, "member_exists", "This user is already a workspace member.") from exc

    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="workspace_member.added",
        entity_type="workspace_member",
        entity_id=member.id,
        after_state={"user_id": str(member.user_id), "role": member.role},
    )
    return member


def change_workspace_member_role(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    member_id: uuid.UUID,
    new_role: WorkspaceRole,
) -> WorkspaceMember:
    require_capability(actor_role, Capability.MANAGE_MEMBERS)
    member = _member_or_404(session, workspace_id, member_id)
    if member.role == new_role.value:
        return member
    if member.role == WorkspaceRole.OWNER.value and _owner_count(session, workspace_id) <= 1:
        raise AppError(409, "last_owner", "A workspace must retain at least one owner.")

    previous_role = member.role
    member.role = new_role.value
    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="workspace_member.role_changed",
        entity_type="workspace_member",
        entity_id=member.id,
        before_state={"role": previous_role},
        after_state={"role": member.role},
    )
    return member


def remove_workspace_member(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    actor: AuthenticatedUser,
    actor_role: str,
    member_id: uuid.UUID,
) -> None:
    require_capability(actor_role, Capability.MANAGE_MEMBERS)
    member = _member_or_404(session, workspace_id, member_id)
    if member.role == WorkspaceRole.OWNER.value and _owner_count(session, workspace_id) <= 1:
        raise AppError(409, "last_owner", "A workspace must retain at least one owner.")

    removed_state = {"user_id": str(member.user_id), "role": member.role}
    session.delete(member)
    session.flush()
    record_audit_event(
        session,
        workspace_id=workspace_id,
        actor_user_id=actor.user_id,
        actor_type=ActorType.USER,
        action="workspace_member.removed",
        entity_type="workspace_member",
        entity_id=member_id,
        before_state=removed_state,
    )
