from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.api.v1.demo_dependencies import DemoAuthenticatedSession, get_demo_session_context
from app.core.config import Settings
from app.domain.demo.ip import hash_client_ip
from app.domain.demo.service import DEMO_LABEL, DEMO_SEED_VERSION, demo_expiry
from app.main import create_app

TEST_SECRET = "test-demo-ip-hash-secret-0123456789abcdef"
DEFAULT_CLIENT_IP = "203.0.113.7"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _settings(integration_settings: Settings, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "database_url": integration_settings.database_url,
        "migration_database_url": integration_settings.migration_database_url,
        "demo_cleanup_database_url": integration_settings.demo_cleanup_database_url,
        "cors_origins": ["http://localhost:5173"],
        "supabase_url": None,
        "supabase_jwt_issuer": None,
        "supabase_jwks_url": None,
        "log_level": "WARNING",
        "demo_enabled": True,
        "demo_ip_hash_secret": TEST_SECRET,
        "demo_token_ttl_seconds": 1800,
        "demo_trusted_proxy_cidrs": [],
        "demo_issue_window_seconds": 900,
        "demo_issue_per_ip_limit": 5,
        "demo_max_active_sessions": 50,
        "demo_daily_limit": 500,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@contextmanager
def _demo_client(
    integration_settings: Settings,
    *,
    client_ip: str = DEFAULT_CLIENT_IP,
    **overrides: Any,
) -> Iterator[tuple[TestClient, FastAPI, Settings]]:
    settings = _settings(integration_settings, **overrides)
    app = create_app(settings)
    with TestClient(app, client=(client_ip, 12345)) as client:
        yield client, app, settings


def _clear_demo_state(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as connection, connection.begin():
        connection.execute(text("DELETE FROM workspaces WHERE is_demo = true"))
        connection.execute(text("DELETE FROM demo_issuance_events"))


@pytest.fixture(autouse=True)
def clean_demo_state(migrator_engine: Engine) -> Iterator[None]:
    _clear_demo_state(migrator_engine)
    yield
    _clear_demo_state(migrator_engine)


def _issue(client: TestClient, *, headers: dict[str, str] | None = None) -> dict[str, Any]:
    response = client.post("/api/v1/demo/sessions", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _session_row(migrator_engine: Engine, token: str) -> dict[str, Any]:
    with migrator_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT id, token_hash, workspace_id, created_ip_hash, status, expires_at "
                "FROM demo_sessions WHERE token_hash = :token_hash"
            ),
            {"token_hash": _hash(token)},
        ).one()
    return {
        "id": row[0],
        "token_hash": row[1],
        "workspace_id": row[2],
        "created_ip_hash": row[3],
        "status": row[4],
        "expires_at": row[5],
    }


def test_demo_expiry_uses_the_database_transaction_clock(
    app_engine: Engine,
    integration_settings: Settings,
) -> None:
    settings = _settings(integration_settings, demo_token_ttl_seconds=1800)
    with Session(app_engine) as session, session.begin():
        database_now = session.scalar(text("SELECT now()"))
        expires_at = demo_expiry(session, settings)
    assert database_now is not None
    assert expires_at - database_now == timedelta(seconds=1800)


def test_api_does_not_use_the_cleanup_database_url(integration_settings: Settings) -> None:
    with _demo_client(
        integration_settings,
        demo_cleanup_database_url=(
            "postgresql+psycopg://dueboard_demo_cleanup_executor:wrong@127.0.0.1:1/dueboard"
        ),
    ) as (client, _app, _settings):
        assert client.post("/api/v1/demo/sessions").status_code == 201


def test_demo_endpoints_fail_closed_when_disabled(api_client: TestClient) -> None:
    for method, path in (
        ("post", "/api/v1/demo/sessions"),
        ("get", "/api/v1/demo/session"),
        ("delete", "/api/v1/demo/session"),
        ("post", "/api/v1/demo/session/reset"),
    ):
        response = api_client.request(method, path)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "demo_unavailable"


def test_issue_returns_hash_only_token_and_no_internal_identifiers(
    integration_settings: Settings,
    migrator_engine: Engine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    with _demo_client(integration_settings) as (client, _app, _settings):
        response = client.post("/api/v1/demo/sessions")

    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    body = response.json()
    assert set(body) == {"token", "token_type", "expires_at", "seed_version", "label"}
    assert body["token_type"] == "demo"
    assert body["seed_version"] == DEMO_SEED_VERSION
    assert body["label"] == DEMO_LABEL
    assert len(body["token"]) == 64
    assert "session_id" not in response.text
    assert "workspace_id" not in response.text

    row = _session_row(migrator_engine, body["token"])
    assert row["token_hash"] == _hash(body["token"])
    assert row["token_hash"] != body["token"]
    assert row["created_ip_hash"] == hash_client_ip(DEFAULT_CLIENT_IP, TEST_SECRET)
    assert row["status"] == "active"

    with migrator_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT is_demo FROM workspaces WHERE id = :id"),
                {"id": row["workspace_id"]},
            )
            is True
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM demo_sessions WHERE token_hash = :raw"),
                {"raw": body["token"]},
            )
            == 0
        )

    assert body["token"] not in caplog.text
    assert DEFAULT_CLIENT_IP not in caplog.text


def test_get_session_returns_only_status_and_no_internal_identifiers(
    integration_settings: Settings,
    migrator_engine: Engine,
) -> None:
    with _demo_client(integration_settings) as (client, _app, _settings):
        issued = _issue(client)
        row = _session_row(migrator_engine, issued["token"])
        response = client.get(
            "/api/v1/demo/session",
            headers={"X-Demo-Token": issued["token"]},
        )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"expires_at", "seed_version", "label", "active"}
    assert body["active"] is True
    assert body["seed_version"] == DEMO_SEED_VERSION
    assert body["label"] == DEMO_LABEL
    assert str(row["id"]) not in response.text
    assert str(row["workspace_id"]) not in response.text


def test_get_session_binds_transaction_local_demo_context(
    integration_settings: Settings,
    migrator_engine: Engine,
) -> None:
    with _demo_client(integration_settings) as (client, app, _settings):
        issued = _issue(client)
        row = _session_row(migrator_engine, issued["token"])

        @app.get("/_test/demo-context")
        def demo_context(
            context: Annotated[DemoAuthenticatedSession, Depends(get_demo_session_context)],
        ) -> dict[str, str | None]:
            return {
                "session": context.session.scalar(
                    text("SELECT current_setting('app.current_demo_session_id', true)")
                ),
                "workspace": context.session.scalar(
                    text("SELECT current_setting('app.current_demo_workspace_id', true)")
                ),
                "token_hash": context.session.scalar(
                    text("SELECT current_setting('app.current_demo_token_hash', true)")
                ),
                "current_workspace": context.session.scalar(
                    text("SELECT current_setting('app.current_workspace_id', true)")
                ),
                "current_user": context.session.scalar(
                    text("SELECT current_setting('app.current_user_id', true)")
                ),
            }

        response = client.get(
            "/_test/demo-context",
            headers={"X-Demo-Token": issued["token"]},
        )

    assert response.status_code == 200
    assert response.json() == {
        "session": str(row["id"]),
        "workspace": str(row["workspace_id"]),
        "token_hash": _hash(issued["token"]),
        "current_workspace": str(row["workspace_id"]),
        "current_user": "",
    }


def test_invalid_expired_and_revoked_tokens_are_rejected(
    integration_settings: Settings,
    migrator_engine: Engine,
) -> None:
    with _demo_client(integration_settings) as (client, _app, _settings):
        invalid = client.get(
            "/api/v1/demo/session",
            headers={"X-Demo-Token": _hash("not-a-session")},
        )
        assert invalid.status_code == 401
        assert invalid.json()["error"]["code"] == "demo_unauthorized"

        issued = _issue(client)
        assert (
            client.delete(
                "/api/v1/demo/session",
                headers={"X-Demo-Token": issued["token"]},
            ).status_code
            == 204
        )
        assert (
            client.delete(
                "/api/v1/demo/session",
                headers={"X-Demo-Token": issued["token"]},
            ).status_code
            == 204
        )
        revoked = client.get(
            "/api/v1/demo/session",
            headers={"X-Demo-Token": issued["token"]},
        )
        assert revoked.status_code == 401
        assert (
            client.post(
                "/api/v1/demo/session/reset",
                headers={"X-Demo-Token": issued["token"]},
            ).status_code
            == 401
        )

        expired_token = _hash(f"expired-{uuid.uuid4()}")
        expired_workspace = _issue(client)
        expired_row = _session_row(migrator_engine, expired_workspace["token"])
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(
                text("DELETE FROM demo_sessions WHERE token_hash = :token_hash"),
                {"token_hash": _hash(expired_workspace["token"])},
            )
            connection.execute(
                text(
                    "INSERT INTO demo_sessions (token_hash, workspace_id, seed_version, "
                    "status, created_at, expires_at, created_ip_hash) "
                    "VALUES (:token_hash, :workspace_id, :seed_version, 'active', "
                    "now() - interval '2 hours', now() - interval '1 hour', :ip_hash)"
                ),
                {
                    "token_hash": expired_token,
                    "workspace_id": expired_row["workspace_id"],
                    "seed_version": DEMO_SEED_VERSION,
                    "ip_hash": _hash("expired-ip"),
                },
            )
        expired = client.get(
            "/api/v1/demo/session",
            headers={"X-Demo-Token": expired_token},
        )
        assert expired.status_code == 401


def test_authentication_modes_are_isolated(integration_settings: Settings) -> None:
    with _demo_client(integration_settings) as (client, _app, _settings):
        bearer_on_issue = client.post(
            "/api/v1/demo/sessions",
            headers={"Authorization": "Bearer not-a-supabase-token"},
        )
        assert bearer_on_issue.status_code == 401
        assert bearer_on_issue.json()["error"]["code"] == "demo_unauthorized"

        issued = _issue(client)
        for method, path in (
            ("get", "/api/v1/demo/session"),
            ("delete", "/api/v1/demo/session"),
            ("post", "/api/v1/demo/session/reset"),
        ):
            response = client.request(
                method,
                path,
                headers={
                    "Authorization": "Bearer not-a-supabase-token",
                    "X-Demo-Token": issued["token"],
                },
            )
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "demo_unauthorized"

        demo_on_normal = client.get(
            "/api/v1/me",
            headers={"X-Demo-Token": issued["token"]},
        )
        assert demo_on_normal.status_code == 401
        assert demo_on_normal.json()["error"]["code"] == "unauthorized"


def test_per_ip_rate_limit_is_enforced(integration_settings: Settings) -> None:
    with _demo_client(integration_settings, demo_issue_per_ip_limit=1) as (
        client,
        _app,
        _settings,
    ):
        assert client.post("/api/v1/demo/sessions").status_code == 201
        limited = client.post("/api/v1/demo/sessions")
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) > 0
        body = limited.json()
        assert body["error"]["code"] == "demo_rate_limited"
        assert "create_demo_session" not in limited.text
        assert "SQL" not in limited.text
        assert "postgres" not in limited.text


def test_active_session_capacity_is_enforced(integration_settings: Settings) -> None:
    with _demo_client(integration_settings, demo_max_active_sessions=1) as (
        client,
        _app,
        _settings,
    ):
        assert client.post("/api/v1/demo/sessions").status_code == 201
        capacity = client.post("/api/v1/demo/sessions")
        assert capacity.status_code == 429
        assert int(capacity.headers["retry-after"]) > 0
        assert capacity.json()["error"]["code"] == "demo_rate_limited"


def test_daily_issuance_limit_is_enforced(integration_settings: Settings) -> None:
    with _demo_client(integration_settings, demo_daily_limit=1) as (
        client,
        _app,
        _settings,
    ):
        assert client.post("/api/v1/demo/sessions").status_code == 201
        daily = client.post("/api/v1/demo/sessions")
        assert daily.status_code == 429
        assert int(daily.headers["retry-after"]) > 0


def test_trusted_untrusted_and_malformed_forwarding_headers(
    integration_settings: Settings,
    migrator_engine: Engine,
) -> None:
    with _demo_client(
        integration_settings,
        client_ip="10.1.2.3",
        demo_trusted_proxy_cidrs=["10.0.0.0/8"],
    ) as (client, _app, _settings):
        trusted = client.post(
            "/api/v1/demo/sessions",
            headers={"X-Forwarded-For": "203.0.113.9, 10.1.2.3"},
        )
        assert trusted.status_code == 201
        assert _session_row(migrator_engine, trusted.json()["token"])[
            "created_ip_hash"
        ] == hash_client_ip("203.0.113.9", TEST_SECRET)

        malformed = client.post(
            "/api/v1/demo/sessions",
            headers={"X-Forwarded-For": "not-an-ip, 10.1.2.3"},
        )
        assert malformed.status_code == 400
        assert malformed.json()["error"]["code"] == "demo_request_invalid"

    with _demo_client(
        integration_settings,
        client_ip="198.51.100.7",
        demo_trusted_proxy_cidrs=["10.0.0.0/8"],
    ) as (client, _app, _settings):
        untrusted = client.post(
            "/api/v1/demo/sessions",
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert untrusted.status_code == 201
        assert _session_row(migrator_engine, untrusted.json()["token"])[
            "created_ip_hash"
        ] == hash_client_ip("198.51.100.7", TEST_SECRET)

    with _demo_client(
        integration_settings,
        client_ip="2001:db8::1",
        demo_trusted_proxy_cidrs=["2001:db8::1/128"],
    ) as (client, _app, _settings):
        ipv6 = client.post(
            "/api/v1/demo/sessions",
            headers={"X-Forwarded-For": "2001:db8::2"},
        )
        assert ipv6.status_code == 201
        assert _session_row(migrator_engine, ipv6.json()["token"])[
            "created_ip_hash"
        ] == hash_client_ip("2001:db8::2", TEST_SECRET)


def test_reset_revokes_old_session_and_returns_new_token_after_commit(
    integration_settings: Settings,
    migrator_engine: Engine,
) -> None:
    with _demo_client(integration_settings) as (client, _app, _settings):
        old = _issue(client)
        old_row = _session_row(migrator_engine, old["token"])

        reset = client.post(
            "/api/v1/demo/session/reset",
            headers={"X-Demo-Token": old["token"]},
        )
        assert reset.status_code == 201
        assert reset.headers["cache-control"] == "no-store"
        assert reset.headers["pragma"] == "no-cache"
        new = reset.json()
        assert new["token"] != old["token"]
        assert set(new) == {"token", "token_type", "expires_at", "seed_version", "label"}

        assert (
            client.get(
                "/api/v1/demo/session",
                headers={"X-Demo-Token": old["token"]},
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/api/v1/demo/session",
                headers={"X-Demo-Token": new["token"]},
            ).status_code
            == 200
        )

    with migrator_engine.connect() as connection:
        old_status = connection.scalar(
            text("SELECT status FROM demo_sessions WHERE id = :id"),
            {"id": old_row["id"]},
        )
        new_workspace = connection.scalar(
            text("SELECT workspace_id FROM demo_sessions WHERE token_hash = :token_hash"),
            {"token_hash": _hash(new["token"])},
        )
    assert old_status == "revoked"
    assert new_workspace != old_row["workspace_id"]


def test_failed_reset_rolls_back_revocation(integration_settings: Settings) -> None:
    with _demo_client(integration_settings, demo_issue_per_ip_limit=1) as (
        client,
        _app,
        _settings,
    ):
        issued = _issue(client)
        reset = client.post(
            "/api/v1/demo/session/reset",
            headers={"X-Demo-Token": issued["token"]},
        )
        assert reset.status_code == 429
        assert (
            client.get(
                "/api/v1/demo/session",
                headers={"X-Demo-Token": issued["token"]},
            ).status_code
            == 200
        )


def test_commit_failure_never_returns_a_token(
    integration_settings: Settings,
    migrator_engine: Engine,
) -> None:
    settings = _settings(integration_settings)
    app = create_app(settings)
    with migrator_engine.connect() as connection, connection.begin():
        connection.execute(
            text(
                "CREATE FUNCTION app._test_fail_demo_commit() RETURNS trigger "
                "LANGUAGE plpgsql AS $$ BEGIN "
                "RAISE EXCEPTION 'forced commit failure' USING ERRCODE = '23514'; "
                "END $$"
            )
        )
        connection.execute(
            text(
                "CREATE CONSTRAINT TRIGGER _test_fail_demo_commit "
                "AFTER INSERT ON public.demo_sessions "
                "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
                "EXECUTE FUNCTION app._test_fail_demo_commit()"
            )
        )
    try:
        with TestClient(
            app,
            client=(DEFAULT_CLIENT_IP, 12345),
            raise_server_exceptions=False,
        ) as client:
            response = client.post("/api/v1/demo/sessions")
    finally:
        with migrator_engine.connect() as connection, connection.begin():
            connection.execute(
                text("DROP TRIGGER IF EXISTS _test_fail_demo_commit ON public.demo_sessions")
            )
            connection.execute(text("DROP FUNCTION IF EXISTS app._test_fail_demo_commit()"))

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "forced commit failure" not in response.text
    assert "token" not in response.text
    with migrator_engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM workspaces WHERE is_demo = true")) == 0
        assert connection.scalar(text("SELECT count(*) FROM demo_sessions")) == 0


def test_issuance_database_failure_is_internal_and_never_returns_a_token(
    integration_settings: Settings,
) -> None:
    settings = _settings(
        integration_settings,
        database_url="postgresql+psycopg://dueboard_app:secret@127.0.0.1:1/dueboard",
    )
    app = create_app(settings)
    with TestClient(app, client=(DEFAULT_CLIENT_IP, 12345)) as client:
        response = client.post("/api/v1/demo/sessions")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "demo_unavailable"
    assert "token" not in body
    assert "secret" not in response.text
    assert "postgres" not in response.text
    assert "SQL" not in response.text


def test_concurrent_issuance_respects_database_rate_limit(
    integration_settings: Settings,
    migrator_engine: Engine,
    cleanup_executor_engine: Engine,
) -> None:
    token_a = _hash(f"concurrent-{uuid.uuid4()}")
    token_b = _hash(f"concurrent-{uuid.uuid4()}")
    ip_hash = _hash(f"concurrent-ip-{uuid.uuid4()}")
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )

    def issue(token_hash: str) -> bool:
        with engine.connect() as connection, connection.begin():
            try:
                connection.execute(
                    text(
                        "SELECT * FROM app.create_demo_session("
                        ":token, now() + interval '10 minutes', :ip, :seed, 900, 1, 50, 500)"
                    ),
                    {
                        "token": token_hash,
                        "ip": ip_hash,
                        "seed": DEMO_SEED_VERSION,
                    },
                ).one()
                return True
            except DBAPIError:
                return False

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(issue, [token_a, token_b]))
    finally:
        engine.dispose()

    assert sorted(results) == [False, True]

    with migrator_engine.connect() as connection:
        stored = [
            row[0]
            for row in connection.execute(
                text("SELECT token_hash FROM demo_sessions WHERE token_hash = ANY(:tokens)"),
                {"tokens": [token_a, token_b]},
            )
        ]
    assert len(stored) == 1
    app_engine = create_engine(integration_settings.database_url or "")
    try:
        with app_engine.connect() as connection, connection.begin():
            connection.execute(text("SELECT app.revoke_demo_session(:token)"), {"token": stored[0]})
    finally:
        app_engine.dispose()
    with cleanup_executor_engine.connect() as connection, connection.begin():
        connection.execute(text("SELECT app.cleanup_demo_sessions(100)"))
