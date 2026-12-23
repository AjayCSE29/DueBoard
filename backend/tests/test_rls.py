from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.domain.ai.models import AgentRun
from app.domain.audit.models import AuditEvent
from app.domain.fees.models import FeeObligation, FeeStructure
from app.domain.idempotency.models import IdempotencyKey
from app.domain.identity.models import Workspace, WorkspaceMember
from app.domain.imports.models import ImportedTransaction, StatementImport
from app.domain.notifications.models import Reminder, ReminderObligation
from app.domain.outbox.models import OutboxEvent
from app.domain.payments.models import PaymentAllocation, Receipt
from app.domain.reconciliation.models import ReconciliationCandidate
from app.domain.students.models import Student
from tests.integration_helpers import (
    ALL_TENANT_TABLES,
    WORKSPACE_TABLE_NAMES,
    TwoTenants,
)


@contextmanager
def context_connection(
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


def _set_context(session: Session, user_id: uuid.UUID, workspace_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('app.current_user_id', :value, true)"),
        {"value": str(user_id)},
    )
    session.execute(
        text("SELECT set_config('app.current_workspace_id', :value, true)"),
        {"value": str(workspace_id)},
    )


def test_rls_uses_non_bypass_app_role(app_engine: Engine) -> None:
    with app_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT current_user, "
                "(SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user), "
                "(SELECT rolsuper FROM pg_roles WHERE rolname = current_user)"
            )
        ).one()

    assert row[0] == "dueboard_app"
    assert row[1] is False
    assert row[2] is False


@pytest.mark.parametrize("table", WORKSPACE_TABLE_NAMES)
def test_workspace_a_cannot_read_workspace_b(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
    table: str,
) -> None:
    with context_connection(
        app_engine, seeded_tenants.a.user_id, seeded_tenants.a.workspace_id
    ) as connection:
        visible_a = connection.scalar(
            text(f"SELECT count(*) FROM {table} WHERE workspace_id = :workspace_id"),
            {"workspace_id": seeded_tenants.a.workspace_id},
        )
        visible_b = connection.scalar(
            text(f"SELECT count(*) FROM {table} WHERE workspace_id = :workspace_id"),
            {"workspace_id": seeded_tenants.b.workspace_id},
        )

    assert visible_a == 1
    assert visible_b == 0


@pytest.mark.parametrize("table", ["workspaces", "workspace_members"])
def test_special_tenant_tables_are_isolated(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
    table: str,
) -> None:
    column = "id" if table == "workspaces" else "workspace_id"
    with context_connection(
        app_engine, seeded_tenants.a.user_id, seeded_tenants.a.workspace_id
    ) as connection:
        visible_a = connection.scalar(
            text(f"SELECT count(*) FROM {table} WHERE {column} = :row_id"),
            {"row_id": seeded_tenants.a.workspace_id},
        )
        visible_b = connection.scalar(
            text(f"SELECT count(*) FROM {table} WHERE {column} = :row_id"),
            {"row_id": seeded_tenants.b.workspace_id},
        )

    assert visible_a == 1
    assert visible_b == 0


@pytest.mark.parametrize("table", ALL_TENANT_TABLES)
def test_missing_context_returns_no_rows(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
    table: str,
) -> None:
    del seeded_tenants
    with app_engine.connect() as connection, connection.begin():
        count = connection.scalar(text(f"SELECT count(*) FROM {table}"))

    assert count == 0


def test_pooled_connection_does_not_retain_context(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    with context_connection(
        app_engine, seeded_tenants.a.user_id, seeded_tenants.a.workspace_id
    ) as connection:
        assert connection.scalar(text("SELECT count(*) FROM students")) == 1
    with context_connection(
        app_engine, seeded_tenants.b.user_id, seeded_tenants.b.workspace_id
    ) as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM students WHERE workspace_id = :workspace_id"),
                {"workspace_id": seeded_tenants.b.workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM students WHERE workspace_id = :workspace_id"),
                {"workspace_id": seeded_tenants.a.workspace_id},
            )
            == 0
        )
    with app_engine.connect() as connection, connection.begin():
        assert connection.scalar(text("SELECT count(*) FROM students")) == 0


def _insert_attempts(tenants: TwoTenants) -> dict[str, object]:
    b = tenants.b
    input_hash = hashlib.sha256(b"insert-attempt").hexdigest()
    return {
        "workspaces": Workspace(
            name="Cross tenant workspace",
            timezone="Asia/Kolkata",
            currency="INR",
            is_demo=False,
            demo_seed_version=None,
            created_by=b.user_id,
        ),
        "workspace_members": WorkspaceMember(
            workspace_id=b.workspace_id,
            user_id=tenants.a.user_id,
            role="viewer",
        ),
        "students": Student(
            workspace_id=b.workspace_id,
            display_name="Cross tenant student",
            status="active",
        ),
        "fee_structures": FeeStructure(
            workspace_id=b.workspace_id,
            student_id=b.student_id,
            amount_paise=100,
            cadence="monthly",
            due_day=5,
            start_date=date(2026, 1, 1),
            is_active=True,
        ),
        "fee_obligations": FeeObligation(
            workspace_id=b.workspace_id,
            student_id=b.student_id,
            fee_structure_id=None,
            period_start=date(2027, 1, 1),
            period_end=date(2027, 1, 31),
            due_date=date(2027, 1, 5),
            amount_paise=100,
            lifecycle_status="active",
        ),
        "statement_imports": StatementImport(
            workspace_id=b.workspace_id,
            original_filename="cross.csv",
            file_sha256=hashlib.sha256(b"cross-import").hexdigest(),
            status="uploaded",
            row_count=0,
            accepted_count=0,
            rejected_count=0,
            duplicate_count=0,
            created_by=tenants.a.user_id,
        ),
        "imported_transactions": ImportedTransaction(
            workspace_id=b.workspace_id,
            origin="statement",
            import_id=b.import_id,
            source_row_number=99,
            txn_date=date(2026, 2, 1),
            amount_paise=100,
            direction="credit",
            dedupe_fingerprint=hashlib.sha256(b"cross-transaction").hexdigest(),
            status="unmatched",
        ),
        "reconciliation_candidates": ReconciliationCandidate(
            workspace_id=b.workspace_id,
            transaction_id=b.transaction_id,
            obligation_id=b.obligation_id,
            score=10,
            score_version="insert-attempt.v1",
            signals={"cross_tenant": True},
            status="suggested",
        ),
        "payment_allocations": PaymentAllocation(
            workspace_id=b.workspace_id,
            transaction_id=b.transaction_id,
            obligation_id=b.obligation_id,
            amount_paise=100,
            confirmed_by=tenants.a.user_id,
            confirmed_at=datetime.now(UTC),
            status="posted",
        ),
        "receipts": Receipt(
            workspace_id=b.workspace_id,
            allocation_id=b.allocation_id,
            receipt_number="CROSS-1",
            issued_at=datetime.now(UTC),
            snapshot={"cross": True},
            status="issued",
        ),
        "reminders": Reminder(
            workspace_id=b.workspace_id,
            student_id=b.student_id,
            body="Cross tenant reminder",
            status="drafted",
            channel="whatsapp_link",
            created_by=tenants.a.user_id,
        ),
        "reminder_obligations": ReminderObligation(
            workspace_id=b.workspace_id,
            reminder_id=b.reminder_id,
            obligation_id=b.obligation_id,
        ),
        "audit_events": AuditEvent(
            workspace_id=b.workspace_id,
            sequence=99,
            actor_user_id=tenants.a.user_id,
            actor_type="user",
            action="cross.attempt",
            entity_type="student",
            entity_id=b.student_id,
        ),
        "outbox_events": OutboxEvent(
            workspace_id=b.workspace_id,
            aggregate_type="student",
            aggregate_id=b.student_id,
            event_type="cross.attempt",
            payload={"student_id": str(b.student_id)},
            attempts=0,
        ),
        "agent_runs": AgentRun(
            workspace_id=b.workspace_id,
            agent_name="cross",
            prompt_version="v1",
            task_type="test",
            model="test",
            status="succeeded",
            input_hash=input_hash,
        ),
        "idempotency_keys": IdempotencyKey(
            workspace_id=b.workspace_id,
            key="cross-tenant-key-1",
            endpoint="/test",
            request_hash=hashlib.sha256(b"cross-request").hexdigest(),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
    }


def test_workspace_a_cannot_insert_into_workspace_b(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    for table, entity in _insert_attempts(seeded_tenants).items():
        with Session(app_engine) as session, pytest.raises(DBAPIError), session.begin():
            _set_context(
                session,
                seeded_tenants.a.user_id,
                seeded_tenants.a.workspace_id,
            )
            session.add(entity)
            session.flush()
        assert table


@pytest.mark.parametrize("table", ALL_TENANT_TABLES)
def test_workspace_a_cannot_update_workspace_b(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
    table: str,
) -> None:
    b = seeded_tenants.b
    if table == "idempotency_keys":
        statement = text(
            "UPDATE idempotency_keys SET endpoint = endpoint "
            "WHERE workspace_id = :workspace_id AND key = :key"
        )
        params: dict[str, object] = {
            "workspace_id": b.workspace_id,
            "key": b.idempotency_key,
        }
    elif table == "workspaces":
        statement = text("UPDATE workspaces SET name = name WHERE id = :row_id")
        params = {"row_id": b.workspace_id}
    else:
        statement = text(f"UPDATE {table} SET workspace_id = workspace_id WHERE id = :row_id")
        params = {"row_id": b.row_ids[table]}

    with Session(app_engine) as session:
        if table in {"audit_events", "outbox_events"}:
            with pytest.raises(DBAPIError), session.begin():
                _set_context(
                    session,
                    seeded_tenants.a.user_id,
                    seeded_tenants.a.workspace_id,
                )
                session.execute(statement, params)
        else:
            with session.begin():
                _set_context(
                    session,
                    seeded_tenants.a.user_id,
                    seeded_tenants.a.workspace_id,
                )
                result = session.execute(statement, params)
                assert result.rowcount == 0


@pytest.mark.parametrize("table", ALL_TENANT_TABLES)
def test_workspace_a_cannot_delete_workspace_b(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
    table: str,
) -> None:
    b = seeded_tenants.b
    if table == "idempotency_keys":
        statement = text(
            "DELETE FROM idempotency_keys WHERE workspace_id = :workspace_id AND key = :key"
        )
        params: dict[str, object] = {
            "workspace_id": b.workspace_id,
            "key": b.idempotency_key,
        }
    elif table == "workspaces":
        statement = text("DELETE FROM workspaces WHERE id = :row_id")
        params = {"row_id": b.workspace_id}
    else:
        statement = text(f"DELETE FROM {table} WHERE id = :row_id")
        params = {"row_id": b.row_ids[table]}

    with Session(app_engine) as session:
        if table == "workspace_members":
            # Owners may delete members, but workspace A's owner cannot see B's rows.
            with session.begin():
                _set_context(
                    session,
                    seeded_tenants.a.user_id,
                    seeded_tenants.a.workspace_id,
                )
                result = session.execute(statement, params)
                assert result.rowcount == 0
        else:
            with pytest.raises(DBAPIError), session.begin():
                _set_context(
                    session,
                    seeded_tenants.a.user_id,
                    seeded_tenants.a.workspace_id,
                )
                session.execute(statement, params)


def test_workspace_id_cannot_be_changed(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    b = seeded_tenants.b
    with Session(app_engine) as session, pytest.raises(DBAPIError), session.begin():
        _set_context(session, a.user_id, a.workspace_id)
        session.execute(
            text("UPDATE students SET workspace_id = :new_workspace WHERE id = :student"),
            {"new_workspace": b.workspace_id, "student": a.student_id},
        )

    with Session(migrator_engine) as session:
        workspace_id = session.scalar(
            text("SELECT workspace_id FROM students WHERE id = :student"),
            {"student": a.student_id},
        )
    assert workspace_id == a.workspace_id


def test_audit_events_are_append_only_for_app_role(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    attempts = (
        ("UPDATE audit_events SET action = 'tampered' WHERE id = :id", {"id": a.audit_id}),
        ("DELETE FROM audit_events WHERE id = :id", {"id": a.audit_id}),
        ("TRUNCATE audit_events", {}),
    )
    for sql, params in attempts:
        with (
            app_engine.connect() as connection,
            pytest.raises(DBAPIError),
            connection.begin(),
        ):
            connection.execute(
                text("SELECT set_config('app.current_user_id', :value, true)"),
                {"value": str(a.user_id)},
            )
            connection.execute(
                text("SELECT set_config('app.current_workspace_id', :value, true)"),
                {"value": str(a.workspace_id)},
            )
            connection.execute(text(sql), params)


def test_demo_workspace_is_hidden_from_ordinary_membership(
    app_engine: Engine,
    migrator_engine: Engine,
) -> None:
    from app.db.seed import DEMO_USER_ID, DEMO_WORKSPACE_ID, seed_demo_workspace

    with Session(migrator_engine) as session, session.begin():
        seed_demo_workspace(session, reset=True)

    with context_connection(app_engine, DEMO_USER_ID, DEMO_WORKSPACE_ID) as connection:
        assert connection.scalar(text("SELECT count(*) FROM workspaces")) == 0
        assert connection.scalar(text("SELECT count(*) FROM students")) == 0
        assert connection.scalar(text("SELECT count(*) FROM fee_obligations")) == 0


def test_obligation_balances_view_is_derived_and_rls_scoped(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    with context_connection(
        app_engine, seeded_tenants.a.user_id, seeded_tenants.a.workspace_id
    ) as connection:
        row = connection.execute(
            text(
                "SELECT amount_paise, paid_paise, outstanding_paise, settlement_status "
                "FROM fee_obligation_balances WHERE obligation_id = :obligation"
            ),
            {"obligation": seeded_tenants.a.obligation_id},
        ).one()
        other = connection.scalar(
            text("SELECT count(*) FROM fee_obligation_balances WHERE obligation_id = :obligation"),
            {"obligation": seeded_tenants.b.obligation_id},
        )

    assert row == (450_000, 200_000, 250_000, "partially_paid")
    assert other == 0

    with context_connection(
        app_engine, seeded_tenants.b.user_id, seeded_tenants.b.workspace_id
    ) as connection:
        status = connection.scalar(
            text(
                "SELECT settlement_status FROM fee_obligation_balances "
                "WHERE obligation_id = :obligation"
            ),
            {"obligation": seeded_tenants.b.obligation_id},
        )
    assert status == "paid"


def test_rls_is_enabled_and_policies_exist(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'r' "
                "AND c.relname <> 'alembic_version'"
            )
        ).all()
        rls = dict(rows)
        policy_names = {
            row[0]
            for row in connection.execute(
                text("SELECT policyname FROM pg_policies WHERE schemaname = 'public'")
            )
        }
        owners = dict(
            connection.execute(
                text("SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'public'")
            ).all()
        )

    demo_tables = (
        "demo_template_versions",
        "demo_sessions",
        "demo_issuance_events",
    )
    assert len(rls) == 19
    assert all(rls.values())
    assert all(rls[table] for table in demo_tables)
    for table in ALL_TENANT_TABLES:
        if table not in {"workspaces", "workspace_members"}:
            assert f"{table}_select" in policy_names
            assert f"{table}_insert" in policy_names
    assert "workspaces_select" in policy_names
    assert "workspace_members_select_self" in policy_names
    assert "demo_sessions_session_select" in policy_names
    assert "demo_sessions_cleanup_delete" in policy_names
    assert "demo_template_versions_provisioner_select" in policy_names
    for table, owner in owners.items():
        if table != "alembic_version":
            assert owner == "dueboard_migrator", table
    assert "audit_events_update" not in policy_names
    assert "audit_events_delete" not in policy_names


def test_app_role_cannot_create_schema_or_table(app_engine: Engine) -> None:
    with app_engine.connect() as connection, pytest.raises(DBAPIError), connection.begin():
        connection.execute(text("CREATE TABLE public.not_allowed (id int)"))
    with app_engine.connect() as connection:
        assert connection.scalar(text("SELECT has_schema_privilege('public', 'CREATE')")) is False


def test_admin_cannot_demote_or_replace_owner_membership(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    admin_user = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add(
            WorkspaceMember(
                workspace_id=a.workspace_id,
                user_id=admin_user,
                role="admin",
            )
        )

    with Session(app_engine) as session, session.begin():
        _set_context(session, admin_user, a.workspace_id)
        result = session.execute(
            text("UPDATE workspace_members SET role = 'viewer' WHERE id = :member_id"),
            {"member_id": a.member_id},
        )
        assert result.rowcount == 0

    with Session(migrator_engine) as session:
        role = session.scalar(
            text("SELECT role FROM workspace_members WHERE id = :member_id"),
            {"member_id": a.member_id},
        )
    assert role == "owner"


def test_viewer_is_read_only_under_rls(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    viewer_user = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add(
            WorkspaceMember(
                workspace_id=a.workspace_id,
                user_id=viewer_user,
                role="viewer",
            )
        )

    with app_engine.connect() as connection, connection.begin():
        connection.execute(
            text("SELECT set_config('app.current_user_id', :value, true)"),
            {"value": str(viewer_user)},
        )
        connection.execute(
            text("SELECT set_config('app.current_workspace_id', :value, true)"),
            {"value": str(a.workspace_id)},
        )
        assert connection.scalar(text("SELECT count(*) FROM students")) == 1
        update_result = connection.execute(
            text("UPDATE students SET display_name = 'Tampered' WHERE id = :id"),
            {"id": a.student_id},
        )
        assert update_result.rowcount == 0
        with pytest.raises(DBAPIError):
            connection.execute(
                text(
                    "INSERT INTO students (id, workspace_id, display_name, status) "
                    "VALUES (:id, :workspace_id, 'Viewer insert', 'active')"
                ),
                {"id": uuid.uuid4(), "workspace_id": a.workspace_id},
            )


def test_workspace_identity_fields_are_immutable(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    with Session(app_engine) as session, pytest.raises(DBAPIError), session.begin():
        _set_context(session, a.user_id, a.workspace_id)
        session.execute(
            text("UPDATE workspaces SET is_demo = true WHERE id = :workspace_id"),
            {"workspace_id": a.workspace_id},
        )
    with Session(migrator_engine) as session:
        is_demo = session.scalar(
            text("SELECT is_demo FROM workspaces WHERE id = :workspace_id"),
            {"workspace_id": a.workspace_id},
        )
    assert is_demo is False


def test_admin_can_manage_business_but_not_settings_or_memberships(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    admin_user = uuid.uuid4()
    tutor_user = uuid.uuid4()
    tutor_member_id = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add_all(
            [
                WorkspaceMember(
                    workspace_id=a.workspace_id,
                    user_id=admin_user,
                    role="admin",
                ),
                WorkspaceMember(
                    id=tutor_member_id,
                    workspace_id=a.workspace_id,
                    user_id=tutor_user,
                    role="tutor",
                ),
            ]
        )

    with Session(app_engine) as session, session.begin():
        _set_context(session, admin_user, a.workspace_id)
        assert session.scalar(text("SELECT count(*) FROM workspace_members")) == 3

        session.add(
            Student(
                workspace_id=a.workspace_id,
                display_name="Admin-created student",
                status="active",
            )
        )
        session.flush()
        updated_student = session.execute(
            text("UPDATE students SET display_name = 'Admin-updated' WHERE id = :id"),
            {"id": a.student_id},
        )
        assert updated_student.rowcount == 1

        updated_workspace = session.execute(
            text("UPDATE workspaces SET name = 'Admin rename attempt' WHERE id = :id"),
            {"id": a.workspace_id},
        )
        assert updated_workspace.rowcount == 0

        owner_change = session.execute(
            text("UPDATE workspace_members SET role = 'viewer' WHERE id = :id"),
            {"id": a.member_id},
        )
        assert owner_change.rowcount == 0

        tutor_promotion = session.execute(
            text("UPDATE workspace_members SET role = 'owner' WHERE id = :id"),
            {"id": tutor_member_id},
        )
        assert tutor_promotion.rowcount == 0

        tutor_delete = session.execute(
            text("DELETE FROM workspace_members WHERE id = :id"),
            {"id": tutor_member_id},
        )
        assert tutor_delete.rowcount == 0

    with Session(app_engine) as session, pytest.raises(DBAPIError), session.begin():
        _set_context(session, admin_user, a.workspace_id)
        session.add(
            WorkspaceMember(
                workspace_id=a.workspace_id,
                user_id=uuid.uuid4(),
                role="viewer",
            )
        )
        session.flush()


def test_owner_can_insert_update_and_delete_members(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    target_user = uuid.uuid4()
    with Session(app_engine) as session, session.begin():
        _set_context(session, a.user_id, a.workspace_id)
        member = WorkspaceMember(
            workspace_id=a.workspace_id,
            user_id=target_user,
            role="tutor",
        )
        session.add(member)
        session.flush()
        member.role = "viewer"
        session.flush()
        member_id = member.id
        session.delete(member)
        session.flush()

    with Session(migrator_engine) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM workspace_members WHERE id = :id"),
                {"id": member_id},
            )
            == 0
        )


def test_admin_can_read_member_list_but_tutor_only_sees_self(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    a = seeded_tenants.a
    admin_user = uuid.uuid4()
    tutor_user = uuid.uuid4()
    with Session(migrator_engine) as session, session.begin():
        session.add_all(
            [
                WorkspaceMember(
                    workspace_id=a.workspace_id,
                    user_id=admin_user,
                    role="admin",
                ),
                WorkspaceMember(
                    workspace_id=a.workspace_id,
                    user_id=tutor_user,
                    role="tutor",
                ),
            ]
        )

    with context_connection(app_engine, admin_user, a.workspace_id) as connection:
        assert connection.scalar(text("SELECT count(*) FROM workspace_members")) == 3
    with context_connection(app_engine, tutor_user, a.workspace_id) as connection:
        assert connection.scalar(text("SELECT count(*) FROM workspace_members")) == 1
