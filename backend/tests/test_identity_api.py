from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, get_jwt_verifier
from app.auth.types import AuthenticatedUser
from app.core.errors import AppError
from app.db.seed import DEMO_USER_ID, seed_demo_workspace
from app.domain.enums import Capability
from app.domain.identity.capabilities import (
    capabilities_for,
    has_capability,
    require_capability,
)
from app.domain.identity.models import Workspace, WorkspaceMember
from tests.auth_helpers import MockJWKS, ec_key, token_for, verifier
from tests.integration_helpers import TwoTenants


def authenticate(app: FastAPI, user_id: uuid.UUID) -> None:
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=user_id)


def _set_membership_role(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            update(WorkspaceMember)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
            .values(role=role)
        )


def _delete_membership(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            delete(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
        )


def test_unauthenticated_request_returns_401(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_invalid_token_returns_401(api_app: FastAPI, api_client: TestClient) -> None:
    key = ec_key()
    other = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)
    api_app.dependency_overrides[get_jwt_verifier] = lambda: verifier_instance
    try:
        response = api_client.get(
            "/api/v1/me",
            headers={"Authorization": f"Bearer {token_for(other, kid=key.kid)}"},
        )
    finally:
        import asyncio

        asyncio.run(client.aclose())

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_valid_token_returns_verified_subject(
    api_app: FastAPI,
    api_client: TestClient,
) -> None:
    key = ec_key()
    subject = uuid.uuid4()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)
    api_app.dependency_overrides[get_jwt_verifier] = lambda: verifier_instance
    try:
        response = api_client.get(
            "/api/v1/me",
            headers={"Authorization": f"Bearer {token_for(key, subject=str(subject))}"},
        )
    finally:
        import asyncio

        asyncio.run(client.aclose())

    assert response.status_code == 200
    assert response.json() == {"user_id": str(subject)}


def test_me_lists_only_authorized_workspaces(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    authenticate(api_app, seeded_tenants.a.user_id)

    me = api_client.get("/api/v1/me")
    workspaces = api_client.get("/api/v1/me/workspaces")

    assert me.status_code == 200
    assert me.json()["user_id"] == str(seeded_tenants.a.user_id)
    assert workspaces.status_code == 200
    body = workspaces.json()["workspaces"]
    assert [item["id"] for item in body] == [str(seeded_tenants.a.workspace_id)]
    assert body[0]["role"] == "owner"


def test_workspace_access_requires_membership(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    authenticate(api_app, seeded_tenants.a.user_id)

    allowed = api_client.get(f"/api/v1/workspaces/{seeded_tenants.a.workspace_id}")
    denied = api_client.get(f"/api/v1/workspaces/{seeded_tenants.b.workspace_id}")
    denied_by_header = api_client.get(
        f"/api/v1/workspaces/{seeded_tenants.b.workspace_id}",
        headers={"X-Workspace-ID": str(seeded_tenants.b.workspace_id)},
    )

    assert allowed.status_code == 200
    assert allowed.json()["id"] == str(seeded_tenants.a.workspace_id)
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "workspace_not_found"
    assert denied_by_header.status_code == 404


def test_role_cannot_be_elevated_through_request_data(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    _set_membership_role(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        role="viewer",
    )
    authenticate(api_app, a.user_id)

    response = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}",
        params={"role": "owner", "user_id": str(uuid.uuid4())},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "viewer"
    assert has_capability("viewer", Capability.VIEW_WORKSPACE)
    assert not has_capability("viewer", Capability.MANAGE_MEMBERS)
    with pytest.raises(AppError) as error:
        require_capability("viewer", Capability.MANAGE_MEMBERS)
    assert error.value.status_code == 403


def test_membership_changes_are_reflected(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)

    _set_membership_role(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        role="admin",
    )
    promoted = api_client.get(f"/api/v1/workspaces/{a.workspace_id}")
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    _delete_membership(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
    )
    removed = api_client.get(f"/api/v1/workspaces/{a.workspace_id}")
    listed = api_client.get("/api/v1/me/workspaces")
    assert removed.status_code == 404
    assert listed.json() == {"workspaces": []}


def test_create_workspace_atomically_adds_owner(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    delete_workspace: object,
) -> None:
    authenticate(api_app, seeded_tenants.a.user_id)

    response = api_client.post(
        "/api/v1/workspaces",
        json={"name": "New Tutor Workspace", "timezone": "Asia/Kolkata"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "owner"
    assert body["name"] == "New Tutor Workspace"
    created_id = uuid.UUID(body["id"])
    try:
        with Session(migrator_engine) as session:
            workspace = session.get(Workspace, created_id)
            membership = session.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == created_id,
                    WorkspaceMember.user_id == seeded_tenants.a.user_id,
                )
            )
        assert workspace is not None
        assert workspace.created_by == seeded_tenants.a.user_id
        assert workspace.is_demo is False
        assert membership is not None
        assert membership.role == "owner"
    finally:
        delete_workspace(created_id)  # type: ignore[operator]


def test_workspace_creation_rejects_client_owner_or_role(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    authenticate(api_app, seeded_tenants.a.user_id)

    response = api_client.post(
        "/api/v1/workspaces",
        json={
            "name": "Injected Owner",
            "owner_id": str(seeded_tenants.b.user_id),
            "role": "owner",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_demo_workspace_is_not_listed_for_demo_user(
    api_app: FastAPI,
    api_client: TestClient,
    migrator_engine: Engine,
) -> None:
    with Session(migrator_engine) as session, session.begin():
        seed_demo_workspace(session, reset=True)
    authenticate(api_app, DEMO_USER_ID)

    response = api_client.get("/api/v1/me/workspaces")

    assert response.status_code == 200
    assert response.json() == {"workspaces": []}


def test_capability_matrix_matches_product_roles() -> None:
    owner = capabilities_for("owner")
    admin = capabilities_for("admin")
    tutor = capabilities_for("tutor")
    viewer = capabilities_for("viewer")

    assert owner == frozenset(Capability)
    assert {
        Capability.MANAGE_STUDENTS,
        Capability.MANAGE_FEES,
        Capability.MANAGE_IMPORTS,
        Capability.MANAGE_RECONCILIATION,
        Capability.MANAGE_REMINDERS,
        Capability.VIEW_AUDIT,
        Capability.VIEW_MEMBERS,
    } <= admin
    assert Capability.MANAGE_WORKSPACE not in admin
    assert Capability.MANAGE_MEMBERS not in admin
    assert Capability.MANAGE_AI not in admin
    assert {
        Capability.MANAGE_STUDENTS,
        Capability.MANAGE_FEES,
        Capability.MANAGE_IMPORTS,
        Capability.MANAGE_RECONCILIATION,
        Capability.MANAGE_REMINDERS,
    } <= tutor
    assert Capability.MANAGE_WORKSPACE not in tutor
    assert Capability.MANAGE_MEMBERS not in tutor
    assert Capability.VIEW_MEMBERS not in tutor
    assert Capability.VIEW_AUDIT not in tutor
    assert viewer == frozenset({Capability.VIEW_WORKSPACE, Capability.VIEW_AUDIT})
    assert capabilities_for("invalid") == frozenset()

    require_capability("owner", Capability.MANAGE_MEMBERS)
    for role in ("admin", "tutor", "viewer"):
        with pytest.raises(AppError) as error:
            require_capability(role, Capability.MANAGE_MEMBERS)
        assert error.value.status_code == 403


def _add_membership(
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> uuid.UUID:
    membership = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user_id,
        role=role,
    )
    with Session(engine) as session, session.begin():
        session.add(membership)
        session.flush()
        return membership.id


def test_admin_can_read_members_but_cannot_mutate_them(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    _set_membership_role(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        role="admin",
    )
    owner_user = uuid.uuid4()
    owner_member_id = _add_membership(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=owner_user,
        role="owner",
    )
    tutor_user = uuid.uuid4()
    tutor_member_id = _add_membership(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=tutor_user,
        role="tutor",
    )
    authenticate(api_app, a.user_id)

    listed = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/members")
    assert listed.status_code == 200
    assert {member["id"] for member in listed.json()["members"]} >= {
        str(owner_member_id),
        str(tutor_member_id),
    }

    create = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/members",
        json={"user_id": str(uuid.uuid4()), "role": "viewer"},
    )
    promote = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/members/{tutor_member_id}",
        json={"role": "owner"},
    )
    owner_change = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/members/{owner_member_id}",
        json={"role": "viewer"},
    )
    delete = api_client.delete(f"/api/v1/workspaces/{a.workspace_id}/members/{tutor_member_id}")
    forged_role = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/members?role=owner",
        json={"user_id": str(uuid.uuid4()), "role": "viewer"},
    )
    foreign_workspace = api_client.get(
        f"/api/v1/workspaces/{seeded_tenants.b.workspace_id}/members"
    )

    for response in (create, promote, owner_change, delete, forged_role):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"
    assert foreign_workspace.status_code == 404


def test_tutor_and_viewer_cannot_view_or_manage_members(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    for role in ("tutor", "viewer"):
        _set_membership_role(
            migrator_engine,
            workspace_id=a.workspace_id,
            user_id=a.user_id,
            role=role,
        )
        authenticate(api_app, a.user_id)
        listed = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/members")
        created = api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/members",
            json={"user_id": str(uuid.uuid4()), "role": "viewer"},
        )
        updated = api_client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/members/{uuid.uuid4()}",
            json={"role": "owner"},
        )
        deleted = api_client.delete(f"/api/v1/workspaces/{a.workspace_id}/members/{uuid.uuid4()}")
        assert listed.status_code == 403
        assert created.status_code == 403
        assert updated.status_code == 403
        assert deleted.status_code == 403


def test_owner_can_add_update_promote_and_remove_members(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    target_user = uuid.uuid4()

    created = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/members",
        json={"user_id": str(target_user), "role": "tutor"},
    )
    assert created.status_code == 201
    member_id = created.json()["id"]
    assert created.json()["role"] == "tutor"

    promoted = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/members/{member_id}",
        json={"role": "admin"},
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    promoted_owner = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/members/{member_id}",
        json={"role": "owner"},
    )
    assert promoted_owner.status_code == 200
    assert promoted_owner.json()["role"] == "owner"

    deleted = api_client.delete(f"/api/v1/workspaces/{a.workspace_id}/members/{member_id}")
    assert deleted.status_code == 204

    with Session(migrator_engine) as session:
        assert (
            session.scalar(
                select(WorkspaceMember).where(WorkspaceMember.id == uuid.UUID(member_id))
            )
            is None
        )
        actions = session.scalars(
            text(
                "SELECT action FROM audit_events "
                "WHERE workspace_id = :workspace_id ORDER BY sequence"
            ),
            {"workspace_id": a.workspace_id},
        ).all()
    assert actions == [
        "test.seeded",
        "workspace_member.added",
        "workspace_member.role_changed",
        "workspace_member.role_changed",
        "workspace_member.removed",
    ]


def test_owner_cannot_demote_or_remove_the_last_owner(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)

    demote = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/members/{a.member_id}",
        json={"role": "viewer"},
    )
    remove = api_client.delete(f"/api/v1/workspaces/{a.workspace_id}/members/{a.member_id}")

    assert demote.status_code == 409
    assert demote.json()["error"]["code"] == "last_owner"
    assert remove.status_code == 409
    assert remove.json()["error"]["code"] == "last_owner"
