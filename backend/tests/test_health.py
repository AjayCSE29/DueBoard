from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_database_health
from app.core.config import Settings
from app.main import create_app
from tests.conftest import HealthyDatabase, UnavailableDatabase


def test_live_works_without_database(client: TestClient) -> None:
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_returns_503_when_database_is_not_configured(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "database_unavailable"
    assert "database" in body["error"]["message"].lower()


def test_ready_returns_200_with_healthy_database(app: FastAPI) -> None:
    app.dependency_overrides[get_database_health] = lambda: HealthyDatabase()

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_returns_503_with_unavailable_database(app: FastAPI) -> None:
    app.dependency_overrides[get_database_health] = lambda: UnavailableDatabase()

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"


def test_ready_handles_real_unreachable_database_without_leaking_secrets(
    settings: Settings,
) -> None:
    unreachable = settings.model_copy(
        update={
            "database_url": ("postgresql+psycopg://dueboard_app:do-not-leak@127.0.0.1:1/dueboard")
        }
    )
    app = create_app(unreachable)

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "do-not-leak" not in response.text
    assert "127.0.0.1" not in response.text
    assert "postgresql" not in response.text.lower()


def test_ready_returns_200_with_real_configured_database() -> None:
    configured = Settings()
    if not configured.database_url:
        pytest.skip("DATABASE_URL is not configured for the integration check.")

    app = create_app(
        configured.model_copy(
            update={
                "environment": "test",
                "log_level": "WARNING",
            }
        )
    )
    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
