from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.types import AuthenticatedUser
from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.identity.models import WorkspaceMember
from app.domain.students.models import Student
from tests.integration_helpers import TwoTenants


def authenticate(app: FastAPI, user_id: uuid.UUID) -> None:
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=user_id)


def _set_role(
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


def _create_student(
    client: TestClient,
    workspace_id: uuid.UUID,
    **payload: object,
) -> dict[str, object]:
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/students",
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _audit_events(engine: Engine, workspace_id: uuid.UUID) -> list[AuditEvent]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(AuditEvent)
                .where(AuditEvent.workspace_id == workspace_id)
                .order_by(AuditEvent.sequence)
            ).all()
        )


def _audit_count(engine: Engine, workspace_id: uuid.UUID) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.workspace_id == workspace_id)
            )
            or 0
        )


@contextmanager
def _student_rls_connection(
    engine: Engine,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None,
) -> Iterator[Connection]:
    with engine.connect() as connection, connection.begin():
        connection.execute(
            text("SELECT set_config('app.current_user_id', :value, true)"),
            {"value": str(user_id)},
        )
        if workspace_id is not None:
            connection.execute(
                text("SELECT set_config('app.current_workspace_id', :value, true)"),
                {"value": str(workspace_id)},
            )
        yield connection


def test_list_students_is_paginated_stable_and_bounded(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    for name in ("Alpha", "beta", "delta", "Gamma"):
        _create_student(api_client, a.workspace_id, display_name=name)

    first = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page": 1, "page_size": 2},
    )
    second = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page": 2, "page_size": 2},
    )
    third = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page": 3, "page_size": 2},
    )
    too_large = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page_size": 101},
    )
    zero_page = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page": 0},
    )

    assert first.status_code == second.status_code == third.status_code == 200
    body = first.json()
    assert body["total"] == 5
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert body["total_pages"] == 3
    assert [item["display_name"] for item in body["students"]] == ["Alpha", "beta"]
    assert [item["display_name"] for item in second.json()["students"]] == ["delta", "Gamma"]
    assert [item["display_name"] for item in third.json()["students"]] == ["Test Student A"]
    assert too_large.status_code == 422
    assert zero_page.status_code == 422


def test_student_ordering_uses_id_as_a_stable_tiebreaker(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    first = _create_student(api_client, a.workspace_id, display_name="Same Name")
    second = _create_student(api_client, a.workspace_id, display_name="Same Name")

    response = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"search": "Same Name", "page_size": 100},
    )
    assert response.status_code == 200
    ids = [item["id"] for item in response.json()["students"]]
    assert ids == sorted([first["id"], second["id"]])


def test_student_search_and_status_filters(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    alpha = _create_student(api_client, a.workspace_id, display_name="Alpha Student")
    beta = _create_student(api_client, a.workspace_id, display_name="Beta Student")
    percent = _create_student(api_client, a.workspace_id, display_name="100% Student")
    archived = _create_student(api_client, a.workspace_id, display_name="Archived Student")
    archive_response = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{archived['id']}/archive"
    )
    assert archive_response.status_code == 200

    search = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"search": "  AlPhA  "},
    )
    wildcard = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"search": "%"},
    )
    active = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students")
    archived_only = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"status": "archived"},
    )
    all_students = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"status": "all"},
    )

    assert [item["id"] for item in search.json()["students"]] == [alpha["id"]]
    assert [item["id"] for item in wildcard.json()["students"]] == [percent["id"]]
    names = {item["display_name"] for item in active.json()["students"]}
    assert {"Alpha Student", "Beta Student", "100% Student", "Test Student A"} <= names
    assert "Archived Student" not in names
    assert [item["id"] for item in archived_only.json()["students"]] == [archived["id"]]
    assert all_students.json()["total"] == 5
    assert beta["id"] in {item["id"] for item in all_students.json()["students"]}


def test_get_student_requires_workspace_membership(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    authenticate(api_app, a.user_id)

    own = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}")
    foreign_id = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students/{b.student_id}")
    foreign_workspace = api_client.get(
        f"/api/v1/workspaces/{b.workspace_id}/students/{b.student_id}"
    )
    missing = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students/{uuid.uuid4()}")

    assert own.status_code == 200
    assert own.json()["id"] == str(a.student_id)
    assert foreign_id.status_code == 404
    assert foreign_id.json()["error"]["code"] == "student_not_found"
    assert foreign_workspace.status_code == 404
    assert foreign_workspace.json()["error"]["code"] == "workspace_not_found"
    assert missing.status_code == 404


def test_unauthenticated_and_demo_token_requests_are_rejected(
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    unauthenticated = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students")
    demo_token = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        headers={"X-Demo-Token": "a" * 64},
    )

    assert unauthenticated.status_code == 401
    assert demo_token.status_code == 401


def test_create_student_trims_fields_and_preserves_nulls(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    before_audit = _audit_count(migrator_engine, a.workspace_id)

    created = _create_student(
        api_client,
        a.workspace_id,
        display_name="  Ada Lovelace  ",
        contact_phone="  +91 98765 43210  ",
        contact_email="  ada@example.test  ",
        guardian_name="  Grace Hopper  ",
        notes="  Private note  ",
    )
    minimal = _create_student(api_client, a.workspace_id, display_name="  Minimal Student  ")

    assert created["display_name"] == "Ada Lovelace"
    assert created["contact_phone"] == "+91 98765 43210"
    assert created["contact_email"] == "ada@example.test"
    assert created["guardian_name"] == "Grace Hopper"
    assert created["notes"] == "Private note"
    assert created["status"] == "active"
    assert created["archived_at"] is None
    assert created["workspace_id"] == str(a.workspace_id)
    assert minimal["display_name"] == "Minimal Student"
    assert minimal["contact_phone"] is None
    assert minimal["contact_email"] is None
    assert minimal["guardian_name"] is None
    assert minimal["notes"] is None

    with Session(migrator_engine) as session:
        stored = session.get(Student, uuid.UUID(str(created["id"])))
        assert stored is not None
        assert stored.contact_phone == "+91 98765 43210"
        assert stored.contact_email == "ada@example.test"
    assert _audit_count(migrator_engine, a.workspace_id) == before_audit + 2


@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": "   "},
        {"display_name": "x" * 121},
        {"display_name": "Long phone", "contact_phone": "1" * 33},
        {"display_name": "Long email", "contact_email": f"{'a' * 243}@example.com"},
        {"display_name": "Long guardian", "guardian_name": "g" * 121},
        {"display_name": "Long notes", "notes": "n" * 4001},
        {"display_name": "Bad email", "contact_email": "not-an-email"},
        {"display_name": "Bad phone", "contact_phone": "call-me"},
        {"display_name": "Injected workspace", "workspace_id": str(uuid.uuid4())},
        {"display_name": "Injected status", "status": "archived"},
    ],
)
def test_create_student_validation(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    payload: dict[str, object],
) -> None:
    authenticate(api_app, seeded_tenants.a.user_id)
    response = api_client.post(
        f"/api/v1/workspaces/{seeded_tenants.a.workspace_id}/students",
        json=payload,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_update_student_preserves_omitted_and_clears_explicit_nulls(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    created = _create_student(
        api_client,
        a.workspace_id,
        display_name="Original Name",
        contact_phone="+91 90000 00000",
        contact_email="original@example.test",
        guardian_name="Original Guardian",
        notes="Original note",
    )
    student_id = created["id"]

    renamed = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"display_name": "  Renamed Student  "},
    )
    assert renamed.status_code == 200
    body = renamed.json()
    assert body["display_name"] == "Renamed Student"
    assert body["contact_phone"] == "+91 90000 00000"
    assert body["contact_email"] == "original@example.test"
    assert body["guardian_name"] == "Original Guardian"
    assert body["notes"] == "Original note"

    cleared = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={
            "contact_phone": None,
            "contact_email": None,
            "guardian_name": None,
            "notes": None,
        },
    )
    assert cleared.status_code == 200
    cleared_body = cleared.json()
    assert cleared_body["display_name"] == "Renamed Student"
    assert cleared_body["contact_phone"] is None
    assert cleared_body["contact_email"] is None
    assert cleared_body["guardian_name"] is None
    assert cleared_body["notes"] is None

    null_name = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"display_name": None},
    )
    unknown = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"status": "archived"},
    )
    workspace_attempt = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"workspace_id": str(seeded_tenants.b.workspace_id)},
    )
    assert null_name.status_code == 422
    assert unknown.status_code == 422
    assert workspace_attempt.status_code == 422

    with Session(migrator_engine) as session:
        stored = session.get(Student, uuid.UUID(str(student_id)))
        assert stored is not None
        assert stored.display_name == "Renamed Student"
        assert stored.contact_phone is None


def test_archive_restore_lifecycle_is_idempotent_and_preserves_financial_history(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    with Session(migrator_engine) as session:
        structure = session.get(FeeStructure, a.structure_id)
        obligation = session.get(FeeObligation, a.obligation_id)
        assert structure is not None and obligation is not None
        structure_state = (structure.id, structure.updated_at)
        obligation_state = (obligation.id, obligation.updated_at)
        before_count = _audit_count(migrator_engine, a.workspace_id)

    first_archive = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/archive"
    )
    assert first_archive.status_code == 200
    archived = first_archive.json()
    assert archived["status"] == "archived"
    assert archived["archived_at"] is not None
    after_first_archive = _audit_count(migrator_engine, a.workspace_id)
    assert after_first_archive == before_count + 1

    repeated_archive = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/archive"
    )
    assert repeated_archive.status_code == 200
    assert repeated_archive.json()["archived_at"] == archived["archived_at"]
    assert _audit_count(migrator_engine, a.workspace_id) == after_first_archive

    first_restore = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/restore"
    )
    assert first_restore.status_code == 200
    restored = first_restore.json()
    assert restored["status"] == "active"
    assert restored["archived_at"] is None
    after_first_restore = _audit_count(migrator_engine, a.workspace_id)
    assert after_first_restore == after_first_archive + 1

    repeated_restore = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/restore"
    )
    assert repeated_restore.status_code == 200
    assert _audit_count(migrator_engine, a.workspace_id) == after_first_restore

    with Session(migrator_engine) as session:
        stored = session.get(Student, a.student_id)
        structure_after = session.get(FeeStructure, a.structure_id)
        obligation_after = session.get(FeeObligation, a.obligation_id)
        assert stored is not None
        assert stored.status == "active"
        assert structure_after is not None and obligation_after is not None
        assert (structure_after.id, structure_after.updated_at) == structure_state
        assert (obligation_after.id, obligation_after.updated_at) == obligation_state


def test_update_noop_and_archive_restore_noops_do_not_append_audit(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    created = _create_student(api_client, a.workspace_id, display_name="No-op Student")
    student_id = created["id"]
    before = _audit_count(migrator_engine, a.workspace_id)

    empty_update = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={},
    )
    same_name = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"display_name": "No-op Student"},
    )
    assert empty_update.status_code == 200
    assert same_name.status_code == 200
    assert _audit_count(migrator_engine, a.workspace_id) == before


def test_audit_events_cover_mutations_without_sensitive_values(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    phone = "+91 98888 77777"
    email = "private.student@example.test"
    guardian = "Private Guardian Name"
    note = "Private note content"
    created = _create_student(
        api_client,
        a.workspace_id,
        display_name="Audit Student",
        contact_phone=phone,
        contact_email=email,
        guardian_name=guardian,
        notes=note,
    )
    student_id = created["id"]

    updated = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"notes": "Updated private note"},
    )
    assert updated.status_code == 200
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}/archive"
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}/restore"
        ).status_code
        == 200
    )

    events = [
        event
        for event in _audit_events(migrator_engine, a.workspace_id)
        if event.action.startswith("student.")
    ]
    assert [event.action for event in events] == [
        "student.created",
        "student.updated",
        "student.archived",
        "student.restored",
    ]
    assert all(event.actor_user_id == a.user_id for event in events)
    assert all(event.entity_type == "student" for event in events)
    assert all(str(event.entity_id) == student_id for event in events)
    assert events[0].metadata_json == {
        "fields": [
            "contact_email",
            "contact_phone",
            "display_name",
            "guardian_name",
            "notes",
        ]
    }
    assert events[1].metadata_json == {"changed_fields": ["notes"]}

    serialized = json.dumps(
        [
            {"before": event.before_state, "after": event.after_state, "meta": event.metadata_json}
            for event in events
        ],
        default=str,
    )
    for sensitive in (phone, email, guardian, note, "Updated private note"):
        assert sensitive not in serialized


@pytest.mark.parametrize("role", ["owner", "admin", "tutor"])
def test_writer_roles_can_manage_students(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    role: str,
) -> None:
    a = seeded_tenants.a
    _set_role(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        role=role,
    )
    authenticate(api_app, a.user_id)

    created = _create_student(api_client, a.workspace_id, display_name=f"{role} Student")
    student_id = created["id"]
    assert (
        api_client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
            json={"display_name": f"{role} Renamed"},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}/archive"
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}/restore"
        ).status_code
        == 200
    )


def test_viewer_can_read_but_cannot_mutate(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    _set_role(
        migrator_engine,
        workspace_id=a.workspace_id,
        user_id=a.user_id,
        role="viewer",
    )
    authenticate(api_app, a.user_id)

    listed = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students")
    fetched = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}")
    create = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        json={"display_name": "Viewer Attempt"},
    )
    update = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}",
        json={"display_name": "Viewer Attempt"},
    )
    archive = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/archive"
    )
    restore = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/restore"
    )

    assert listed.status_code == 200
    assert fetched.status_code == 200
    for response in (create, update, archive, restore):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


def test_cross_workspace_students_cannot_be_read_or_modified(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    authenticate(api_app, a.user_id)

    list_foreign = api_client.get(f"/api/v1/workspaces/{b.workspace_id}/students")
    get_foreign_workspace = api_client.get(
        f"/api/v1/workspaces/{b.workspace_id}/students/{b.student_id}"
    )
    get_foreign_id = api_client.get(f"/api/v1/workspaces/{a.workspace_id}/students/{b.student_id}")
    create_foreign = api_client.post(
        f"/api/v1/workspaces/{b.workspace_id}/students",
        json={"display_name": "Cross Tenant"},
    )
    update_foreign_id = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{b.student_id}",
        json={"display_name": "Cross Tenant"},
    )
    archive_foreign_id = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{b.student_id}/archive"
    )
    injected_workspace = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        json={"display_name": "Injected", "workspace_id": str(b.workspace_id)},
    )

    assert list_foreign.status_code == 404
    assert get_foreign_workspace.status_code == 404
    assert get_foreign_id.status_code == 404
    assert create_foreign.status_code == 404
    assert update_foreign_id.status_code == 404
    assert archive_foreign_id.status_code == 404
    assert injected_workspace.status_code == 422


def test_students_rls_isolates_app_role_connection(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    with _student_rls_connection(app_engine, a.user_id, a.workspace_id) as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM students WHERE workspace_id = :workspace_id"),
                {"workspace_id": a.workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM students WHERE workspace_id = :workspace_id"),
                {"workspace_id": b.workspace_id},
            )
            == 0
        )
    with _student_rls_connection(app_engine, a.user_id, None) as connection:
        assert connection.scalar(text("SELECT count(*) FROM students")) == 0


def test_audit_failure_rolls_back_create_and_update(
    api_app: FastAPI,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr("app.domain.students.service.record_audit_event", fail_audit)
    with TestClient(api_app, raise_server_exceptions=False) as client:
        created = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students",
            json={"display_name": "Should Roll Back"},
        )
        updated = client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}",
            json={"display_name": "Should Not Persist"},
        )
        archived = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/archive"
        )

    assert created.status_code == 500
    assert updated.status_code == 500
    assert archived.status_code == 500
    with Session(migrator_engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(Student)
                .where(Student.display_name == "Should Roll Back")
            )
            == 0
        )
        student = session.get(Student, a.student_id)
        assert student is not None
        assert student.display_name == "Test Student A"
        assert student.status == "active"
        assert student.archived_at is None
