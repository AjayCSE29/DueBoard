from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.cli.demo_cleanup import (
    CleanupConfigurationError,
    CleanupExecutionError,
    main,
    run_cleanup,
    validate_batch_size,
)
from app.core.config import Settings
from tests.integration_helpers import TwoTenants


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _issue_and_revoke(app_engine: Engine) -> tuple[str, uuid.UUID]:
    token = _hash(f"cleanup-token-{uuid.uuid4()}")
    ip_hash = _hash(f"cleanup-ip-{uuid.uuid4()}")
    with app_engine.connect() as connection, connection.begin():
        workspace_id = connection.scalar(
            text(
                "SELECT workspace_id FROM app.create_demo_session(:token, :expires, :ip, 'demo.v1')"
            ),
            {
                "token": token,
                "expires": datetime.now(UTC) + timedelta(minutes=10),
                "ip": ip_hash,
            },
        )
        assert (
            connection.scalar(text("SELECT app.revoke_demo_session(:token)"), {"token": token})
            is True
        )
    assert workspace_id is not None
    return token, workspace_id


def test_cleanup_uses_only_the_cleanup_executor_url(
    app_engine: Engine,
    migrator_engine: Engine,
    integration_settings: Settings,
) -> None:
    _token, workspace_id = _issue_and_revoke(app_engine)
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url="postgresql+psycopg://dueboard_app:wrong@127.0.0.1:1/dueboard",
        demo_cleanup_database_url=integration_settings.demo_cleanup_database_url,
    )

    deleted = run_cleanup(settings, batch_size=100)

    assert deleted >= 1
    with migrator_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM workspaces WHERE id = :workspace_id"),
                {"workspace_id": workspace_id},
            )
            == 0
        )


def test_cleanup_rejects_a_non_cleanup_role(
    integration_settings: Settings,
    seeded_tenants: TwoTenants,
) -> None:
    del seeded_tenants
    settings = Settings(
        _env_file=None,
        environment="test",
        demo_cleanup_database_url=integration_settings.database_url,
    )

    with pytest.raises(CleanupExecutionError):
        run_cleanup(settings, batch_size=100)


def test_cleanup_requires_dedicated_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEMO_CLEANUP_DATABASE_URL", raising=False)
    settings = Settings(_env_file=None, environment="test")
    with pytest.raises(CleanupConfigurationError):
        run_cleanup(settings, batch_size=100)


def test_cleanup_batch_size_is_bounded() -> None:
    assert validate_batch_size(1) == 1
    assert validate_batch_size(1000) == 1000
    for invalid in (0, -1, 1001):
        with pytest.raises(CleanupConfigurationError):
            validate_batch_size(invalid)


def test_cleanup_cli_returns_sanitized_success(
    app_engine: Engine,
    integration_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _token, _workspace_id = _issue_and_revoke(app_engine)
    settings = Settings(
        _env_file=None,
        environment="test",
        demo_cleanup_database_url=integration_settings.demo_cleanup_database_url,
    )
    monkeypatch.setattr("app.cli.demo_cleanup.get_settings", lambda: settings)

    exit_code = main(["--batch-size", "100"])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "deleted=" in output
    assert "postgresql" not in output
    assert integration_settings.demo_cleanup_database_url not in output


def test_cleanup_cli_returns_nonzero_without_configuration(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("DEMO_CLEANUP_DATABASE_URL", raising=False)
    settings = Settings(_env_file=None, environment="test")
    monkeypatch.setattr("app.cli.demo_cleanup.get_settings", lambda: settings)

    exit_code = main(["--batch-size", "100"])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "configuration error" in captured.err
    assert "postgresql" not in captured.err
