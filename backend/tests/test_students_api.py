from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.types import AuthenticatedUser
from app.core.config import Settings
from app.db.context import set_user_context, set_workspace_context
from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.identity.models import WorkspaceMember
from app.domain.students.models import Student
from app.domain.students.service import archive_student, restore_student
from tests.integration_helpers import TenantSeed, TwoTenants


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


def _run_lockstep_transitions(
    engine: Engine,
    seed: TenantSeed,
    first_operation: Callable[[Session], str],
    second_operation: Callable[[Session], str],
) -> tuple[str, str]:
    """Run two independent transactions with the first holding the row lock."""
    results: dict[str, str] = {}
    errors: list[BaseException] = []
    first_ready = threading.Event()
    second_started = threading.Event()

    def configure(session: Session) -> None:
        set_user_context(session, seed.user_id)
        set_workspace_context(session, seed.workspace_id)

    def run_first() -> None:
        try:
            with Session(engine, expire_on_commit=False) as session, session.begin():
                configure(session)
                results["first"] = first_operation(session)
                first_ready.set()
                if not second_started.wait(timeout=10):
                    raise RuntimeError("Second transaction did not start.")
                # Keep the first transaction open so the second attempts the lock.
                time.sleep(0.2)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)
            first_ready.set()

    def run_second() -> None:
        try:
            if not first_ready.wait(timeout=10):
                raise RuntimeError("First transaction did not acquire the row lock.")
            second_started.set()
            with Session(engine, expire_on_commit=False) as session, session.begin():
                configure(session)
                results["second"] = second_operation(session)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    first_thread = threading.Thread(target=run_first)
    second_thread = threading.Thread(target=run_second)
    first_thread.start()
    second_thread.start()
    first_thread.join(timeout=15)
    second_thread.join(timeout=15)
    assert not first_thread.is_alive()
    assert not second_thread.is_alive()
    if errors:
        raise errors[0]
    assert set(results) == {"first", "second"}
    return results["first"], results["second"]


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
    huge_page = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page": 10**20, "page_size": 100},
    )
    unrepresentable_offset = api_client.get(
        f"/api/v1/workspaces/{a.workspace_id}/students",
        params={"page": 2**63 + 1, "page_size": 1},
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
    assert huge_page.status_code == 422
    assert huge_page.json()["error"]["code"] == "validation_error"
    assert unrepresentable_offset.status_code == 422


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
        {"display_name": "Punctuation plus", "contact_phone": "+++"},
        {"display_name": "Punctuation dashes", "contact_phone": "---"},
        {"display_name": "Punctuation parens", "contact_phone": "()"},
        {"display_name": "Too few digits", "contact_phone": "+12"},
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


def test_phone_formats_are_validated_on_create_and_update(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    valid_formats = [
        "+91 98765 43210",
        "9876543210",
        "(022) 1234-5678",
        "+1-202-555-0123",
        "+12 345",
    ]
    for index, phone in enumerate(valid_formats):
        created = _create_student(
            api_client,
            a.workspace_id,
            display_name=f"Phone Format {index}",
            contact_phone=phone,
        )
        assert created["contact_phone"] == phone

    created = _create_student(
        api_client,
        a.workspace_id,
        display_name="Phone Update",
        contact_phone="+91 98765 43210",
    )
    student_id = created["id"]
    updated = api_client.patch(
        f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
        json={"contact_phone": "(022) 1234-5678"},
    )
    assert updated.status_code == 200
    assert updated.json()["contact_phone"] == "(022) 1234-5678"

    for invalid in ("+++", "---", "()", "+12", "abc", "+12+345"):
        response = api_client.patch(
            f"/api/v1/workspaces/{a.workspace_id}/students/{student_id}",
            json={"contact_phone": invalid},
        )
        assert response.status_code == 422, invalid

    with Session(migrator_engine) as session:
        stored = session.get(Student, uuid.UUID(str(student_id)))
        assert stored is not None
        assert stored.contact_phone == "(022) 1234-5678"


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


def test_concurrent_archive_calls_create_one_transition_and_one_audit(
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    integration_settings: Settings,
) -> None:
    a = seeded_tenants.a
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    before = _audit_count(migrator_engine, a.workspace_id)

    def archive(session: Session) -> str:
        return archive_student(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            student_id=a.student_id,
        ).status

    try:
        first, second = _run_lockstep_transitions(engine, a, archive, archive)
    finally:
        engine.dispose()

    assert first == second == "archived"
    assert _audit_count(migrator_engine, a.workspace_id) == before + 1
    with Session(migrator_engine) as session:
        student = session.get(Student, a.student_id)
        assert student is not None
        assert student.status == "archived"
        assert student.archived_at is not None
    actions = [event.action for event in _audit_events(migrator_engine, a.workspace_id)]
    assert actions.count("student.archived") == 1


def test_concurrent_restore_calls_create_one_transition_and_one_audit(
    api_app: FastAPI,
    api_client: TestClient,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    integration_settings: Settings,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    archived = api_client.post(
        f"/api/v1/workspaces/{a.workspace_id}/students/{a.student_id}/archive"
    )
    assert archived.status_code == 200
    before = _audit_count(migrator_engine, a.workspace_id)
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )

    def restore(session: Session) -> str:
        return restore_student(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            student_id=a.student_id,
        ).status

    try:
        first, second = _run_lockstep_transitions(engine, a, restore, restore)
    finally:
        engine.dispose()

    assert first == second == "active"
    assert _audit_count(migrator_engine, a.workspace_id) == before + 1
    with Session(migrator_engine) as session:
        student = session.get(Student, a.student_id)
        assert student is not None
        assert student.status == "active"
        assert student.archived_at is None
    actions = [event.action for event in _audit_events(migrator_engine, a.workspace_id)]
    assert actions.count("student.restored") == 1


def test_concurrent_archive_and_restore_serialize_to_a_valid_state(
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    integration_settings: Settings,
) -> None:
    a = seeded_tenants.a
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def run(operation: Callable[[Session], object]) -> None:
        try:
            barrier.wait(timeout=10)
            with Session(engine, expire_on_commit=False) as session, session.begin():
                set_user_context(session, a.user_id)
                set_workspace_context(session, a.workspace_id)
                operation(session)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    def archive(session: Session) -> object:
        return archive_student(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            student_id=a.student_id,
        )

    def restore(session: Session) -> object:
        return restore_student(
            session,
            workspace_id=a.workspace_id,
            actor=AuthenticatedUser(user_id=a.user_id),
            actor_role="owner",
            student_id=a.student_id,
        )

    archive_thread = threading.Thread(target=run, args=(archive,))
    restore_thread = threading.Thread(target=run, args=(restore,))
    try:
        archive_thread.start()
        restore_thread.start()
        archive_thread.join(timeout=15)
        restore_thread.join(timeout=15)
    finally:
        engine.dispose()

    assert not archive_thread.is_alive()
    assert not restore_thread.is_alive()
    if errors:
        raise errors[0]
    with Session(migrator_engine) as session:
        student = session.get(Student, a.student_id)
        assert student is not None
        assert student.status in {"active", "archived"}
        assert (student.status == "archived") == (student.archived_at is not None)
    actions = [
        event.action
        for event in _audit_events(migrator_engine, a.workspace_id)
        if event.action in {"student.archived", "student.restored"}
    ]
    if student.status == "active":
        assert actions == ["student.archived", "student.restored"]
    else:
        assert actions == ["student.archived"]


def test_audit_failure_rolls_back_create_update_archive_and_restore(
    api_app: FastAPI,
    seeded_tenants: TwoTenants,
    migrator_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = seeded_tenants.a
    authenticate(api_app, a.user_id)
    archived_student_id = uuid.uuid4()
    archived_at = datetime.now(UTC)
    with Session(migrator_engine) as session, session.begin():
        session.add(
            Student(
                id=archived_student_id,
                workspace_id=a.workspace_id,
                display_name="Restore Rollback",
                status="archived",
                archived_at=archived_at,
            )
        )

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
        restored = client.post(
            f"/api/v1/workspaces/{a.workspace_id}/students/{archived_student_id}/restore"
        )

    assert created.status_code == 500
    assert updated.status_code == 500
    assert archived.status_code == 500
    assert restored.status_code == 500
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
        restore_target = session.get(Student, archived_student_id)
        assert restore_target is not None
        assert restore_target.status == "archived"
        assert restore_target.archived_at == archived_at
