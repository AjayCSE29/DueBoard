from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError

from tests.integration_helpers import TwoTenants

DEMO_SEED_VERSION = "demo.v1"
CREATE_SESSION_SIGNATURE = (
    "app.create_demo_session(text, timestamptz, text, text, integer, integer, integer, integer)"
)
DEMO_OWNER_ROLES = (
    "dueboard_demo_session",
    "dueboard_demo_provisioner",
    "dueboard_demo_cleanup",
)
DEMO_EXECUTOR_ROLE = "dueboard_demo_cleanup_executor"
DEMO_TABLES = (
    "demo_template_versions",
    "demo_sessions",
    "demo_issuance_events",
)
DEMO_CORE_TABLES = (
    "students",
    "fee_structures",
    "fee_obligations",
    "statement_imports",
    "imported_transactions",
    "reconciliation_candidates",
)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _token_hash() -> str:
    return _hash(f"demo-token-{uuid.uuid4()}")


def _ip_hash() -> str:
    return _hash(f"demo-ip-{uuid.uuid4()}")


def _set_demo_context(
    connection: Connection,
    session_id: uuid.UUID | None,
    workspace_id: uuid.UUID | None,
    token_hash: str | None,
) -> None:
    values = {
        "app.current_demo_session_id": "" if session_id is None else str(session_id),
        "app.current_demo_workspace_id": ("" if workspace_id is None else str(workspace_id)),
        "app.current_demo_token_hash": "" if token_hash is None else token_hash,
    }
    for name, value in values.items():
        connection.execute(
            text("SELECT set_config(:name, :value, true)"),
            {"name": name, "value": value},
        )


def _issue_demo_session(
    app_engine: Engine,
    *,
    token_hash: str | None = None,
    ip_hash: str | None = None,
    ttl: timedelta = timedelta(minutes=10),
) -> tuple[uuid.UUID, uuid.UUID, str]:
    token = token_hash or _token_hash()
    hashed_ip = ip_hash or _ip_hash()
    with app_engine.connect() as connection, connection.begin():
        row = connection.execute(
            text(
                "SELECT session_id, workspace_id "
                "FROM app.create_demo_session(:token, :expires, :ip, :seed)"
            ),
            {
                "token": token,
                "expires": datetime.now(UTC) + ttl,
                "ip": hashed_ip,
                "seed": DEMO_SEED_VERSION,
            },
        ).one()
    return row[0], row[1], token


@contextmanager
def _demo_session(
    app_engine: Engine,
    migration_engine: Engine,
    cleanup_engine: Engine,
    *,
    ttl: timedelta = timedelta(minutes=10),
) -> Iterator[tuple[uuid.UUID, uuid.UUID, str]]:
    session_id, workspace_id, token = _issue_demo_session(app_engine, ttl=ttl)
    try:
        yield session_id, workspace_id, token
    finally:
        with app_engine.connect() as connection, connection.begin():
            connection.execute(text("SELECT app.revoke_demo_session(:token)"), {"token": token})
        with cleanup_engine.connect() as connection, connection.begin():
            connection.execute(text("SELECT app.cleanup_demo_sessions(1000)"))
        with migration_engine.connect() as connection, connection.begin():
            connection.execute(
                text("DELETE FROM demo_sessions WHERE token_hash = :token"),
                {"token": token},
            )


def _count(engine: Engine, sql: str, **params: Any) -> int:
    with engine.connect() as connection:
        return int(connection.scalar(text(sql), params) or 0)


def _assert_permission_denied(engine: Engine, statement: str) -> None:
    with engine.connect() as connection, pytest.raises(DBAPIError), connection.begin():
        connection.execute(text(statement))


def test_app_cannot_access_demo_tables_directly(app_engine: Engine) -> None:
    for table in DEMO_TABLES:
        for statement in (
            f"SELECT count(*) FROM public.{table}",
            f"UPDATE public.{table} SET created_at = created_at",
            f"DELETE FROM public.{table}",
            f"INSERT INTO public.{table} DEFAULT VALUES",
        ):
            _assert_permission_denied(app_engine, statement)


def test_app_and_cleanup_executor_cannot_set_role_to_demo_owners(
    app_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    for engine in (app_engine, cleanup_executor_engine):
        for role in DEMO_OWNER_ROLES:
            with (
                engine.connect() as connection,
                pytest.raises(DBAPIError),
                connection.begin(),
            ):
                connection.execute(text(f"SET LOCAL ROLE {role}"))


def test_cleanup_executor_has_no_direct_table_privileges(
    cleanup_executor_engine: Engine,
) -> None:
    for table in (*DEMO_TABLES, "workspaces", "students", "fee_obligations"):
        with cleanup_executor_engine.connect() as connection:
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert (
                    connection.scalar(
                        text("SELECT has_table_privilege(current_user, :table, :privilege)"),
                        {"table": f"public.{table}", "privilege": privilege},
                    )
                    is False
                )
    _assert_permission_denied(cleanup_executor_engine, "SELECT count(*) FROM public.demo_sessions")


def test_cleanup_executor_can_execute_only_cleanup(
    cleanup_executor_engine: Engine,
) -> None:
    with cleanup_executor_engine.connect() as connection, connection.begin():
        assert connection.scalar(text("SELECT app.cleanup_demo_sessions(10)")) is not None
    _assert_permission_denied(
        cleanup_executor_engine,
        "SELECT * FROM app.create_demo_session("
        "repeat('a', 64), now() + interval '1 minute', repeat('b', 64), 'demo.v1')",
    )
    _assert_permission_denied(
        cleanup_executor_engine, "SELECT * FROM app.resolve_demo_session(repeat('a', 64))"
    )
    _assert_permission_denied(cleanup_executor_engine, "SELECT app.clone_demo_workspace('demo.v1')")


def test_app_cannot_execute_clone_or_cleanup(app_engine: Engine) -> None:
    _assert_permission_denied(app_engine, "SELECT app.clone_demo_workspace('demo.v1')")
    _assert_permission_denied(app_engine, "SELECT app.cleanup_demo_sessions()")


def test_app_can_execute_approved_demo_functions(app_engine: Engine) -> None:
    token = _token_hash()
    with app_engine.connect() as connection:
        for signature in (
            CREATE_SESSION_SIGNATURE,
            "app.resolve_demo_session(text)",
            "app.revoke_demo_session(text)",
            "app.is_active_demo_session(uuid, uuid, text)",
            "app.is_demo_workspace(uuid)",
        ):
            assert connection.scalar(
                text("SELECT has_function_privilege('dueboard_app', :function, 'EXECUTE')"),
                {"function": signature},
            )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM app.resolve_demo_session(:token)"),
                {"token": token},
            )
            == 0
        )


def test_function_privilege_catalog_matches_adr(migrator_engine: Engine) -> None:
    signatures = {
        "create": CREATE_SESSION_SIGNATURE,
        "clone": "app.clone_demo_workspace(text)",
        "resolve": "app.resolve_demo_session(text)",
        "revoke": "app.revoke_demo_session(text)",
        "is_active": "app.is_active_demo_session(uuid, uuid, text)",
        "is_demo": "app.is_demo_workspace(uuid)",
        "cleanup": "app.cleanup_demo_sessions(integer)",
    }
    expected = {
        ("dueboard_app", "create"): True,
        ("dueboard_app", "resolve"): True,
        ("dueboard_app", "revoke"): True,
        ("dueboard_app", "is_active"): True,
        ("dueboard_app", "is_demo"): True,
        ("dueboard_app", "clone"): False,
        ("dueboard_app", "cleanup"): False,
        ("dueboard_demo_session", "clone"): True,
        ("dueboard_demo_session", "is_demo"): True,
        ("dueboard_demo_session", "cleanup"): False,
        ("dueboard_demo_provisioner", "is_demo"): False,
        ("dueboard_demo_cleanup", "is_demo"): True,
        ("dueboard_demo_cleanup", "clone"): False,
        (DEMO_EXECUTOR_ROLE, "cleanup"): True,
        (DEMO_EXECUTOR_ROLE, "create"): False,
        (DEMO_EXECUTOR_ROLE, "resolve"): False,
        (DEMO_EXECUTOR_ROLE, "revoke"): False,
        (DEMO_EXECUTOR_ROLE, "is_active"): False,
        (DEMO_EXECUTOR_ROLE, "is_demo"): False,
    }
    with migrator_engine.connect() as connection:
        for (role, key), allowed in expected.items():
            actual = connection.scalar(
                text("SELECT has_function_privilege(:role, :function, 'EXECUTE')"),
                {"role": role, "function": signatures[key]},
            )
            assert actual is allowed, (role, key)


def test_function_ownership_and_security_properties(migrator_engine: Engine) -> None:
    expected_owners = {
        "create_demo_session": "dueboard_demo_session",
        "resolve_demo_session": "dueboard_demo_session",
        "revoke_demo_session": "dueboard_demo_session",
        "is_active_demo_session": "dueboard_demo_session",
        "clone_demo_workspace": "dueboard_demo_provisioner",
        "cleanup_demo_sessions": "dueboard_demo_cleanup",
        "is_demo_workspace": "dueboard_migrator",
    }
    with migrator_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'app' AND p.proname = ANY(:names)"
            ),
            {"names": list(expected_owners)},
        ).all()
        by_name = {row[0]: row for row in rows}

        for name, owner in expected_owners.items():
            assert name in by_name
            assert by_name[name][1] == owner, name
            assert by_name[name][2] is True, name
            assert by_name[name][3] == ["search_path=pg_catalog"], name

        helpers = connection.execute(
            text(
                "SELECT p.proname, pg_get_userbyid(p.proowner), p.proconfig "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'app' AND p.proname LIKE 'current_demo_%'"
            )
        ).all()
        assert {row[0] for row in helpers} == {
            "current_demo_session_id",
            "current_demo_workspace_id",
            "current_demo_token_hash",
        }
        for row in helpers:
            assert row[1] == "dueboard_migrator"
            assert row[2] == ["search_path=pg_catalog"]

        public_execute = connection.execute(
            text(
                "SELECT p.proname FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'app' AND p.proname = ANY(:names) "
                "AND EXISTS ("
                "  SELECT 1 FROM aclexplode(p.proacl) a "
                "  WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE'"
                ")"
            ),
            {
                "names": [
                    "create_demo_session",
                    "resolve_demo_session",
                    "revoke_demo_session",
                    "is_active_demo_session",
                    "clone_demo_workspace",
                    "cleanup_demo_sessions",
                    "is_demo_workspace",
                    "prevent_demo_template_mutation",
                    "prevent_demo_session_identity_change",
                ]
            },
        ).all()
        assert public_execute == []


def test_role_catalog_matches_adr(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as connection:
        roles = {
            row[0]: row
            for row in connection.execute(
                text(
                    "SELECT rolname, rolcanlogin, rolsuper, rolbypassrls, "
                    "rolcreatedb, rolcreaterole, rolreplication, rolinherit "
                    "FROM pg_roles WHERE rolname = ANY(:names)"
                ),
                {"names": [*DEMO_OWNER_ROLES, DEMO_EXECUTOR_ROLE]},
            ).all()
        }
        for role in DEMO_OWNER_ROLES:
            assert roles[role][1] is False
            assert roles[role][2:7] == (False, False, False, False, False)
            assert roles[role][7] is False
        assert roles[DEMO_EXECUTOR_ROLE][1] is True
        assert roles[DEMO_EXECUTOR_ROLE][2:7] == (False, False, False, False, False)
        assert roles[DEMO_EXECUTOR_ROLE][7] is False

        memberships = connection.execute(
            text(
                "SELECT granted.rolname, member.rolname, m.inherit_option, m.set_option "
                "FROM pg_auth_members m "
                "JOIN pg_roles granted ON granted.oid = m.roleid "
                "JOIN pg_roles member ON member.oid = m.member "
                "WHERE granted.rolname = ANY(:owners)"
            ),
            {"owners": list(DEMO_OWNER_ROLES)},
        ).all()
        assert {
            (granted, member, inherit, set_option)
            for granted, member, inherit, set_option in memberships
        } == {(role, "dueboard_migrator", False, True) for role in DEMO_OWNER_ROLES}

        for role in ("dueboard_app", DEMO_EXECUTOR_ROLE):
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM pg_auth_members m "
                        "JOIN pg_roles granted ON granted.oid = m.roleid "
                        "JOIN pg_roles member ON member.oid = m.member "
                        "WHERE member.rolname = :role AND granted.rolname = ANY(:owners)"
                    ),
                    {"role": role, "owners": list(DEMO_OWNER_ROLES)},
                )
                == 0
            )

        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM pg_auth_members m "
                    "JOIN pg_roles member ON member.oid = m.member "
                    "WHERE member.rolname = ANY(:owners)"
                ),
                {"owners": list(DEMO_OWNER_ROLES)},
            )
            == 0
        )

        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM pg_class c "
                    "JOIN pg_roles r ON r.oid = c.relowner "
                    "WHERE r.rolname = 'dueboard_demo_provisioner' AND c.relkind = 'r'"
                )
            )
            == 0
        )

        for role in (*DEMO_OWNER_ROLES, DEMO_EXECUTOR_ROLE):
            assert (
                connection.scalar(
                    text("SELECT has_schema_privilege(:role, 'app', 'CREATE')"),
                    {"role": role},
                )
                is False
            )

        public_grants = connection.scalar(
            text(
                "SELECT count(*) FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = ANY(:tables) "
                "AND EXISTS ("
                "  SELECT 1 FROM aclexplode("
                "    COALESCE(c.relacl, acldefault('r', c.relowner))"
                "  ) a WHERE a.grantee = 0"
                ")"
            ),
            {"tables": list(DEMO_TABLES)},
        )
        assert public_grants == 0

        demos = connection.execute(
            text(
                "SELECT tablename, tableowner FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename = ANY(:tables)"
            ),
            {"tables": list(DEMO_TABLES)},
        ).all()
        assert {row[0] for row in demos} == set(DEMO_TABLES)
        assert all(row[1] == "dueboard_migrator" for row in demos)

        rls = dict(
            connection.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
                ),
                {"tables": list(DEMO_TABLES)},
            ).all()
        )
        assert rls == {table: True for table in DEMO_TABLES}

        recursive = connection.scalar(
            text(
                "SELECT count(*) FROM pg_policies "
                "WHERE schemaname = 'public' AND tablename = 'demo_sessions' "
                "AND (COALESCE(qual, '') LIKE '%is_active_demo_session%' "
                "OR COALESCE(with_check, '') LIKE '%is_active_demo_session%')"
            )
        )
        assert recursive == 0


def test_template_is_immutable(migrator_engine: Engine) -> None:
    with (
        migrator_engine.connect() as connection,
        pytest.raises(DBAPIError),
        connection.begin(),
    ):
        connection.execute(
            text("UPDATE demo_template_versions SET checksum = checksum WHERE version = :v"),
            {"v": DEMO_SEED_VERSION},
        )
    with (
        migrator_engine.connect() as connection,
        pytest.raises(DBAPIError),
        connection.begin(),
    ):
        connection.execute(
            text("DELETE FROM demo_template_versions WHERE version = :v"),
            {"v": DEMO_SEED_VERSION},
        )


def test_demo_session_identity_is_immutable(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    with _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
        session_id,
        workspace_id,
        _token,
    ):
        with (
            migrator_engine.connect() as connection,
            pytest.raises(DBAPIError),
            connection.begin(),
        ):
            connection.execute(text("SET LOCAL ROLE dueboard_demo_session"))
            connection.execute(
                text("UPDATE demo_sessions SET workspace_id = :new_workspace WHERE id = :id"),
                {"new_workspace": uuid.uuid4(), "id": session_id},
            )
        assert workspace_id is not None


def test_create_demo_session_clones_synthetic_workspace(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    with _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
        session_id,
        workspace_id,
        token,
    ):
        with migrator_engine.connect() as connection:
            workspace = connection.execute(
                text(
                    "SELECT is_demo, demo_seed_version, created_by FROM workspaces WHERE id = :id"
                ),
                {"id": workspace_id},
            ).one()
            assert workspace == (
                True,
                DEMO_SEED_VERSION,
                uuid.UUID("3e490fde-a6fd-5240-be52-364b267849f4"),
            )

            for table, expected in (
                ("students", 3),
                ("fee_structures", 3),
                ("fee_obligations", 3),
                ("statement_imports", 1),
                ("imported_transactions", 2),
                ("reconciliation_candidates", 1),
            ):
                assert (
                    connection.scalar(
                        text(f"SELECT count(*) FROM {table} WHERE workspace_id = :id"),
                        {"id": workspace_id},
                    )
                    == expected
                )

            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM fee_obligations o "
                        "JOIN students s ON s.workspace_id = o.workspace_id "
                        "AND s.id = o.student_id "
                        "JOIN fee_structures f ON f.workspace_id = o.workspace_id "
                        "AND f.id = o.fee_structure_id "
                        "WHERE o.workspace_id = :id"
                    ),
                    {"id": workspace_id},
                )
                == 3
            )

        with app_engine.connect() as connection, connection.begin():
            _set_demo_context(connection, session_id, workspace_id, token)
            assert connection.scalar(text("SELECT count(*) FROM workspaces")) == 1
            assert connection.scalar(text("SELECT count(*) FROM students")) == 3
            assert connection.scalar(text("SELECT count(*) FROM fee_obligations")) == 3

            _set_demo_context(connection, None, None, None)
            connection.execute(
                text("SELECT set_config('app.current_user_id', :value, true)"),
                {"value": str(uuid.uuid4())},
            )
            connection.execute(
                text("SELECT set_config('app.current_workspace_id', :value, true)"),
                {"value": str(workspace_id)},
            )
            assert connection.scalar(text("SELECT count(*) FROM students")) == 0


def test_demo_context_cannot_read_real_tenant_rows(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    with _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
        session_id,
        workspace_id,
        token,
    ):
        with app_engine.connect() as connection, connection.begin():
            _set_demo_context(connection, session_id, workspace_id, token)
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM students WHERE workspace_id = :id"),
                    {"id": seeded_tenants.a.workspace_id},
                )
                == 0
            )
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM workspaces WHERE id = :id"),
                    {"id": seeded_tenants.a.workspace_id},
                )
                == 0
            )

        with app_engine.connect() as connection, connection.begin():
            connection.execute(
                text("SELECT set_config('app.current_user_id', :value, true)"),
                {"value": str(seeded_tenants.a.user_id)},
            )
            connection.execute(
                text("SELECT set_config('app.current_workspace_id', :value, true)"),
                {"value": str(seeded_tenants.a.workspace_id)},
            )
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM students WHERE workspace_id = :id"),
                    {"id": workspace_id},
                )
                == 0
            )


def test_session_helper_accepts_only_matching_active_session(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    with (
        _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
            session_id,
            workspace_id,
            token,
        ),
        _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
            _other_session_id,
            other_workspace_id,
            _other_token,
        ),
        app_engine.connect() as connection,
    ):
        assert (
            connection.scalar(
                text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                {"s": session_id, "w": workspace_id, "t": token},
            )
            is True
        )
        assert (
            connection.scalar(
                text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                {"s": session_id, "w": workspace_id, "t": _hash("wrong")},
            )
            is False
        )
        assert (
            connection.scalar(
                text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                {"s": session_id, "w": other_workspace_id, "t": token},
            )
            is False
        )
        assert (
            connection.scalar(
                text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                {"s": uuid.uuid4(), "w": workspace_id, "t": token},
            )
            is False
        )


def test_session_helper_rejects_expired_and_revoked_sessions(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    with _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
        session_id,
        workspace_id,
        token,
    ):
        # Expiry is immutable after issuance; create the expired row directly to
        # exercise the helper without mutating a live session.
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(
                text("DELETE FROM demo_sessions WHERE id = :id"),
                {"id": session_id},
            )
            connection.execute(
                text(
                    "INSERT INTO demo_sessions (token_hash, workspace_id, seed_version, "
                    "status, created_at, expires_at, created_ip_hash) "
                    "VALUES (:token, :workspace, :seed, 'active', "
                    "now() - interval '2 hours', now() - interval '1 hour', :ip)"
                ),
                {
                    "token": token,
                    "workspace": workspace_id,
                    "seed": DEMO_SEED_VERSION,
                    "ip": _ip_hash(),
                },
            )
        with app_engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                    {"s": session_id, "w": workspace_id, "t": token},
                )
                is False
            )
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM app.resolve_demo_session(:t)"),
                    {"t": token},
                )
                == 0
            )

    with _demo_session(app_engine, migrator_engine, cleanup_executor_engine) as (
        session_id,
        workspace_id,
        token,
    ):
        with app_engine.connect() as connection, connection.begin():
            assert (
                connection.scalar(text("SELECT app.revoke_demo_session(:t)"), {"t": token}) is True
            )
        with app_engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                    {"s": session_id, "w": workspace_id, "t": token},
                )
                is False
            )


def test_session_helper_rejects_real_non_demo_workspace(
    app_engine: Engine,
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    token = _token_hash()
    workspace_id = seeded_tenants.a.workspace_id
    session_id = uuid.uuid4()
    try:
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(
                text(
                    "INSERT INTO demo_sessions (id, token_hash, workspace_id, seed_version, "
                    "status, expires_at, created_ip_hash) "
                    "VALUES (:id, :token, :workspace, :seed, 'active', "
                    "now() + interval '10 minutes', :ip)"
                ),
                {
                    "id": session_id,
                    "token": token,
                    "workspace": workspace_id,
                    "seed": DEMO_SEED_VERSION,
                    "ip": _ip_hash(),
                },
            )
        with app_engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT app.is_active_demo_session(:s, :w, :t)"),
                    {"s": session_id, "w": workspace_id, "t": token},
                )
                is False
            )
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM app.resolve_demo_session(:t)"),
                    {"t": token},
                )
                == 0
            )
    finally:
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(text("DELETE FROM demo_sessions WHERE id = :id"), {"id": session_id})


def test_arbitrary_context_values_do_not_establish_access(
    app_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    with app_engine.connect() as connection, connection.begin():
        _set_demo_context(
            connection,
            uuid.uuid4(),
            seeded_tenants.a.workspace_id,
            _hash("forged"),
        )
        assert connection.scalar(text("SELECT count(*) FROM students")) == 0
        assert connection.scalar(text("SELECT count(*) FROM workspaces")) == 0

        _set_demo_context(connection, uuid.uuid4(), uuid.uuid4(), _hash("forged"))
        assert connection.scalar(text("SELECT count(*) FROM fee_obligations")) == 0


def test_failed_clone_leaves_no_partial_records(
    app_engine: Engine, migrator_engine: Engine
) -> None:
    before_sessions = _count(app_engine, "SELECT count(*) FROM app.resolve_demo_session('x')")
    with migrator_engine.connect() as connection:
        workspaces_before = connection.scalar(
            text("SELECT count(*) FROM workspaces WHERE is_demo = true")
        )
    with (
        app_engine.connect() as connection,
        pytest.raises(DBAPIError),
        connection.begin(),
    ):
        connection.execute(
            text(
                "SELECT * FROM app.create_demo_session("
                ":token, now() + interval '10 minutes', :ip, 'missing.v1')"
            ),
            {"token": _token_hash(), "ip": _ip_hash()},
        )
    with migrator_engine.connect() as connection:
        workspaces_after = connection.scalar(
            text("SELECT count(*) FROM workspaces WHERE is_demo = true")
        )
    assert before_sessions == 0
    assert workspaces_after == workspaces_before


def test_failed_session_insert_rolls_back_cloned_workspace(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    token = _token_hash()
    ip_hash = _ip_hash()
    workspaces_before = _count(
        migrator_engine, "SELECT count(*) FROM workspaces WHERE is_demo = true"
    )
    session_id, workspace_id, _ = _issue_demo_session(app_engine, token_hash=token, ip_hash=ip_hash)
    with (
        app_engine.connect() as connection,
        pytest.raises(DBAPIError),
        connection.begin(),
    ):
        connection.execute(
            text(
                "SELECT * FROM app.create_demo_session("
                ":token, now() + interval '10 minutes', :ip, :seed)"
            ),
            {"token": token, "ip": ip_hash, "seed": DEMO_SEED_VERSION},
        )
    with migrator_engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT count(*) FROM workspaces WHERE is_demo = true"))
            == workspaces_before + 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM demo_sessions WHERE token_hash = :token"),
                {"token": token},
            )
            == 1
        )

    try:
        assert session_id is not None
        assert workspace_id is not None
    finally:
        with app_engine.connect() as connection, connection.begin():
            connection.execute(text("SELECT app.revoke_demo_session(:token)"), {"token": token})
        with cleanup_executor_engine.connect() as connection, connection.begin():
            connection.execute(text("SELECT app.cleanup_demo_sessions(1000)"))


def test_cleanup_deletes_only_demo_workspaces(
    app_engine: Engine,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    session_id, workspace_id, token = _issue_demo_session(app_engine)
    with app_engine.connect() as connection, connection.begin():
        assert (
            connection.scalar(text("SELECT app.revoke_demo_session(:token)"), {"token": token})
            is True
        )

    with cleanup_executor_engine.connect() as connection, connection.begin():
        assert connection.scalar(text("SELECT app.cleanup_demo_sessions(1000)")) >= 1

    with migrator_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM workspaces WHERE id = :id"), {"id": workspace_id}
            )
            == 0
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM demo_sessions WHERE id = :id"), {"id": session_id}
            )
            == 0
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM workspaces WHERE id = :id"),
                {"id": seeded_tenants.a.workspace_id},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM students WHERE workspace_id = :id"),
                {"id": seeded_tenants.a.workspace_id},
            )
            == 1
        )


def test_cleanup_cannot_delete_real_workspace_bound_session(
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    token = _token_hash()
    session_id = uuid.uuid4()
    try:
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(
                text(
                    "INSERT INTO demo_sessions (id, token_hash, workspace_id, seed_version, "
                    "status, expires_at, created_ip_hash, revoked_at) "
                    "VALUES (:id, :token, :workspace, :seed, 'revoked', "
                    "now() + interval '10 minutes', :ip, now())"
                ),
                {
                    "id": session_id,
                    "token": token,
                    "workspace": seeded_tenants.a.workspace_id,
                    "seed": DEMO_SEED_VERSION,
                    "ip": _ip_hash(),
                },
            )

        with cleanup_executor_engine.connect() as connection, connection.begin():
            connection.execute(text("SELECT app.cleanup_demo_sessions(1000)"))

        with migrator_engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM workspaces WHERE id = :id"),
                    {"id": seeded_tenants.a.workspace_id},
                )
                == 1
            )
            assert (
                connection.scalar(
                    text("SELECT cleanup_attempts FROM demo_sessions WHERE id = :id"),
                    {"id": session_id},
                )
                == 1
            )
    finally:
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(text("DELETE FROM demo_sessions WHERE id = :id"), {"id": session_id})


def test_provisioner_cannot_read_or_mutate_real_tenant_records(
    migrator_engine: Engine,
    seeded_tenants: TwoTenants,
) -> None:
    del seeded_tenants
    for statement in (
        "SELECT count(*) FROM public.students",
        "SELECT count(*) FROM public.workspaces",
        "UPDATE public.students SET display_name = display_name",
        "DELETE FROM public.students",
    ):
        with (
            migrator_engine.connect() as connection,
            pytest.raises(DBAPIError),
            connection.begin(),
        ):
            connection.execute(text("SET LOCAL ROLE dueboard_demo_provisioner"))
            connection.execute(text(statement))


def test_provisioner_cannot_insert_non_demo_workspace(migrator_engine: Engine) -> None:
    workspace_id = uuid.uuid4()
    with (
        migrator_engine.connect() as connection,
        pytest.raises(DBAPIError),
        connection.begin(),
    ):
        connection.execute(text("SET LOCAL ROLE dueboard_demo_provisioner"))
        connection.execute(
            text("SELECT set_config('app.demo_provisioning_workspace_id', :id, true)"),
            {"id": str(workspace_id)},
        )
        connection.execute(
            text(
                "INSERT INTO public.workspaces "
                "(id, name, timezone, currency, is_demo, demo_seed_version, created_by) "
                "VALUES (:id, 'Real workspace attempt', 'UTC', 'INR', false, NULL, :creator)"
            ),
            {"id": workspace_id, "creator": str(uuid.uuid4())},
        )


def test_database_rate_ceilings_cannot_be_bypassed(
    app_engine: Engine,
    migrator_engine: Engine,
) -> None:
    attempts = (
        {"window": 901, "ip_limit": 5, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": 6, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": 51, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": 50, "daily": 501},
        {"window": 0, "ip_limit": 5, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": 0, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": 0, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": 50, "daily": 0},
        {"window": -1, "ip_limit": 5, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": -1, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": -1, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": 50, "daily": -1},
        {"window": None, "ip_limit": 5, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": None, "active": 50, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": None, "daily": 500},
        {"window": 900, "ip_limit": 5, "active": 50, "daily": None},
    )
    token_hashes: list[str] = []
    ip_hashes: list[str] = []
    for attempt in attempts:
        token_hash = _token_hash()
        ip_hash = _ip_hash()
        token_hashes.append(token_hash)
        ip_hashes.append(ip_hash)
        with (
            app_engine.connect() as connection,
            pytest.raises(DBAPIError),
            connection.begin(),
        ):
            connection.execute(
                text(
                    "SELECT * FROM app.create_demo_session("
                    ":token, now() + interval '5 minutes', :ip, :seed, "
                    ":window, :ip_limit, :active, :daily)"
                ),
                {
                    "token": token_hash,
                    "ip": ip_hash,
                    "seed": DEMO_SEED_VERSION,
                    "window": attempt["window"],
                    "ip_limit": attempt["ip_limit"],
                    "active": attempt["active"],
                    "daily": attempt["daily"],
                },
            )

    with migrator_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM demo_sessions WHERE token_hash = ANY(:tokens)"),
                {"tokens": token_hashes},
            )
            == 0
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM demo_issuance_events WHERE ip_hash = ANY(:hashes)"),
                {"hashes": ip_hashes},
            )
            == 0
        )


def test_stricter_database_limits_are_allowed(
    app_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    token_hash = _token_hash()
    ip_hash = _ip_hash()
    with app_engine.connect() as connection, connection.begin():
        row = connection.execute(
            text(
                "SELECT session_id, workspace_id FROM app.create_demo_session("
                ":token, now() + interval '5 minutes', :ip, :seed, "
                "60, 1, 50, 500)"
            ),
            {"token": token_hash, "ip": ip_hash, "seed": DEMO_SEED_VERSION},
        ).one()
        assert row[0] is not None
        assert (
            connection.scalar(text("SELECT app.revoke_demo_session(:token)"), {"token": token_hash})
            is True
        )
    with cleanup_executor_engine.connect() as connection, connection.begin():
        connection.execute(text("SELECT app.cleanup_demo_sessions(100)"))


def test_cleanup_uses_database_time_and_bounded_batch(
    app_engine: Engine,
    cleanup_executor_engine: Engine,
    migrator_engine: Engine,
) -> None:
    _assert_permission_denied(app_engine, "SELECT app.cleanup_demo_sessions(1, now())")
    for batch_size in (0, -1, 1001):
        with (
            cleanup_executor_engine.connect() as connection,
            pytest.raises(DBAPIError),
            connection.begin(),
        ):
            connection.execute(
                text("SELECT app.cleanup_demo_sessions(:batch)"),
                {"batch": batch_size},
            )
    with migrator_engine.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'app' AND p.proname = 'cleanup_demo_sessions' "
                    "AND pg_get_function_identity_arguments(p.oid) = 'p_batch_size integer'"
                )
            )
            == 1
        )
