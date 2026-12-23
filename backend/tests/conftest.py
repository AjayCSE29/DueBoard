from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.database import DatabaseUnavailableError
from app.main import create_app


class HealthyDatabase:
    def check(self) -> None:
        return None


class UnavailableDatabase:
    def check(self) -> None:
        raise DatabaseUnavailableError("forced test failure")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        database_url=None,
        migration_database_url=None,
        cors_origins=["http://localhost:5173"],
        log_level="WARNING",
        request_id_header="X-Request-ID",
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
