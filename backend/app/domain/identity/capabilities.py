from __future__ import annotations

from app.core.errors import AppError
from app.domain.enums import Capability, WorkspaceRole

# Role model comes from docs/PRODUCT_SPEC.md and ADR 0017.
# Owner is the only role that may change workspace settings or memberships.
_BUSINESS = frozenset(
    {
        Capability.MANAGE_STUDENTS,
        Capability.MANAGE_FEES,
        Capability.MANAGE_IMPORTS,
        Capability.MANAGE_RECONCILIATION,
        Capability.MANAGE_REMINDERS,
    }
)

_VIEWER = frozenset({Capability.VIEW_WORKSPACE, Capability.VIEW_AUDIT})
_TUTOR = frozenset({Capability.VIEW_WORKSPACE}) | _BUSINESS
_ADMIN = _TUTOR | frozenset({Capability.VIEW_AUDIT, Capability.VIEW_MEMBERS})
_OWNER = frozenset(Capability)

ROLE_CAPABILITIES: dict[WorkspaceRole, frozenset[Capability]] = {
    WorkspaceRole.OWNER: _OWNER,
    WorkspaceRole.ADMIN: _ADMIN,
    WorkspaceRole.TUTOR: _TUTOR,
    WorkspaceRole.VIEWER: _VIEWER,
}


def capabilities_for(role: str) -> frozenset[Capability]:
    try:
        parsed = WorkspaceRole(role)
    except ValueError:
        return frozenset()
    return ROLE_CAPABILITIES[parsed]


def has_capability(role: str, capability: Capability) -> bool:
    return capability in capabilities_for(role)


def require_capability(role: str, capability: Capability) -> None:
    if not has_capability(role, capability):
        raise AppError(403, "forbidden", "You are not allowed to perform this action.")
