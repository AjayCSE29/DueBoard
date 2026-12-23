from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.safety import UnsafePayloadError
from app.domain.audit.service import WorkspaceContextError, record_audit_event
from app.domain.enums import ActorType
from app.domain.outbox.service import enqueue_outbox_event
from tests.integration_helpers import TwoTenants


def _set_context(session: Session, user_id: uuid.UUID, workspace_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('app.current_user_id', :value, true)"),
        {"value": str(user_id)},
    )
    session.execute(
        text("SELECT set_config('app.current_workspace_id', :value, true)"),
        {"value": str(workspace_id)},
    )


def _count(engine: Engine, table: str, workspace_id: uuid.UUID) -> int:
    with engine.connect() as connection:
        return int(
            connection.scalar(
                text(f"SELECT count(*) FROM {table} WHERE workspace_id = :workspace_id"),
                {"workspace_id": workspace_id},
            )
            or 0
        )


def test_audit_sequences_are_monotonic(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
) -> None:
    a = seeded_tenants.a
    with Session(app_engine, expire_on_commit=False) as session:
        with session.begin():
            _set_context(session, a.user_id, a.workspace_id)
            first = record_audit_event(
                session,
                workspace_id=a.workspace_id,
                actor_user_id=a.user_id,
                actor_type=ActorType.USER,
                action="test.first",
                entity_type="student",
                entity_id=a.student_id,
                metadata={"safe": True},
            )
        with session.begin():
            _set_context(session, a.user_id, a.workspace_id)
            second = record_audit_event(
                session,
                workspace_id=a.workspace_id,
                actor_user_id=a.user_id,
                actor_type=ActorType.USER,
                action="test.second",
                entity_type="student",
                entity_id=a.student_id,
            )
        assert (first.sequence, second.sequence) == (2, 3)

    with app_engine.connect() as connection, connection.begin():
        connection.execute(
            text("SELECT set_config('app.current_user_id', :value, true)"),
            {"value": str(a.user_id)},
        )
        connection.execute(
            text("SELECT set_config('app.current_workspace_id', :value, true)"),
            {"value": str(a.workspace_id)},
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM audit_events WHERE workspace_id = :workspace_id"),
                {"workspace_id": a.workspace_id},
            )
            == 3
        )


def test_audit_requires_matching_workspace_context(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    with Session(app_engine) as session, pytest.raises(WorkspaceContextError), session.begin():
        _set_context(session, a.user_id, a.workspace_id)
        record_audit_event(
            session,
            workspace_id=b.workspace_id,
            actor_user_id=a.user_id,
            actor_type=ActorType.USER,
            action="test.wrong.workspace",
            entity_type="student",
            entity_id=a.student_id,
        )
    with Session(app_engine) as session, pytest.raises(WorkspaceContextError), session.begin():
        record_audit_event(
            session,
            workspace_id=a.workspace_id,
            actor_user_id=a.user_id,
            actor_type=ActorType.USER,
            action="test.no.context",
            entity_type="student",
            entity_id=a.student_id,
        )


def test_audit_rejects_mismatched_actor_and_sensitive_metadata(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
) -> None:
    a = seeded_tenants.a
    with Session(app_engine) as session:
        with pytest.raises(WorkspaceContextError), session.begin():
            _set_context(session, a.user_id, a.workspace_id)
            record_audit_event(
                session,
                workspace_id=a.workspace_id,
                actor_user_id=uuid.uuid4(),
                actor_type=ActorType.USER,
                action="test.actor",
                entity_type="student",
                entity_id=a.student_id,
            )
        with pytest.raises(UnsafePayloadError), session.begin():
            _set_context(session, a.user_id, a.workspace_id)
            record_audit_event(
                session,
                workspace_id=a.workspace_id,
                actor_user_id=None,
                actor_type=ActorType.SYSTEM,
                action="test.system",
                entity_type="student",
                entity_id=a.student_id,
                metadata={"token": "secret"},
            )


def test_audit_system_actor_allows_no_user(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
) -> None:
    a = seeded_tenants.a
    with Session(app_engine, expire_on_commit=False) as session:
        with session.begin():
            _set_context(session, a.user_id, a.workspace_id)
            event = record_audit_event(
                session,
                workspace_id=a.workspace_id,
                actor_user_id=None,
                actor_type=ActorType.SYSTEM,
                action="test.system",
                entity_type="student",
                entity_id=a.student_id,
            )
        assert event.sequence == 2
        assert event.actor_user_id is None


def test_audit_sensitive_metadata_is_rejected(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
) -> None:
    a = seeded_tenants.a
    with Session(app_engine) as session, pytest.raises(UnsafePayloadError), session.begin():
        _set_context(session, a.user_id, a.workspace_id)
        record_audit_event(
            session,
            workspace_id=a.workspace_id,
            actor_user_id=a.user_id,
            actor_type=ActorType.USER,
            action="test.sensitive",
            entity_type="student",
            entity_id=a.student_id,
            metadata={"raw_prompt": "do not store"},
        )


def test_outbox_enqueue_joins_transaction_and_rolls_back(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    before = _count(migrator_engine, "outbox_events", a.workspace_id)
    with Session(app_engine) as session:
        transaction = session.begin()
        _set_context(session, a.user_id, a.workspace_id)
        enqueue_outbox_event(
            session,
            workspace_id=a.workspace_id,
            aggregate_type="student",
            aggregate_id=a.student_id,
            event_type="test.rolled_back",
            payload={"student_id": str(a.student_id)},
        )
        session.flush()
        assert (
            session.scalar(
                text(
                    "SELECT count(*) FROM outbox_events "
                    "WHERE workspace_id = :workspace_id AND event_type = 'test.rolled_back'"
                ),
                {"workspace_id": a.workspace_id},
            )
            == 1
        )
        transaction.rollback()

    assert _count(migrator_engine, "outbox_events", a.workspace_id) == before


def test_outbox_rollback_removes_audit_event(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
    migrator_engine: Engine,
) -> None:
    a = seeded_tenants.a
    before = _count(migrator_engine, "audit_events", a.workspace_id)
    with Session(app_engine) as session:
        transaction = session.begin()
        _set_context(session, a.user_id, a.workspace_id)
        record_audit_event(
            session,
            workspace_id=a.workspace_id,
            actor_user_id=a.user_id,
            actor_type=ActorType.USER,
            action="test.rolled_back",
            entity_type="student",
            entity_id=a.student_id,
        )
        transaction.rollback()

    assert _count(migrator_engine, "audit_events", a.workspace_id) == before


def test_outbox_requires_context_and_safe_payload(
    seeded_tenants: TwoTenants,
    app_engine: Engine,
) -> None:
    a = seeded_tenants.a
    with Session(app_engine) as session:
        with pytest.raises(WorkspaceContextError), session.begin():
            enqueue_outbox_event(
                session,
                workspace_id=a.workspace_id,
                aggregate_type="student",
                aggregate_id=a.student_id,
                event_type="test.no_context",
                payload={"student_id": str(a.student_id)},
            )
        with pytest.raises(UnsafePayloadError), session.begin():
            _set_context(session, a.user_id, a.workspace_id)
            enqueue_outbox_event(
                session,
                workspace_id=a.workspace_id,
                aggregate_type="student",
                aggregate_id=a.student_id,
                event_type="test.sensitive",
                payload={"api_key": "secret"},
            )
