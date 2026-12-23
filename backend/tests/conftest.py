from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.database import DatabaseUnavailableError
from app.domain.identity.models import Workspace
from app.main import create_app
from tests.integration_helpers import TwoTenants, create_two_tenants, delete_tenants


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


@pytest.fixture(scope="session")
def integration_settings() -> Settings:
    loaded = Settings()
    if not loaded.database_url or not loaded.migration_database_url:
        pytest.skip("DATABASE_URL and MIGRATION_DATABASE_URL are required for integration tests.")
    return loaded


@pytest.fixture(scope="session")
def cleanup_executor_engine(integration_settings: Settings) -> Iterator[Engine]:
    url = integration_settings.demo_cleanup_database_url
    if not url:
        pytest.skip("DEMO_CLEANUP_DATABASE_URL is required for demo cleanup executor tests.")
    engine = create_engine(url, pool_size=1, max_overflow=0, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def migrator_engine(integration_settings: Settings) -> Iterator[Engine]:
    engine = create_engine(integration_settings.migration_database_url or "")
    try:
        with engine.connect() as connection:
            if connection.scalar(text("SELECT to_regclass('public.students')")) is None:
                pytest.fail("Database schema is not migrated. Run `uv run alembic upgrade head`.")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def app_engine(integration_settings: Settings) -> Iterator[Engine]:
    engine = create_engine(
        integration_settings.database_url or "",
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=True,
    )
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def migrator_session(migrator_engine: Engine) -> Iterator[Session]:
    with Session(migrator_engine) as session, session.begin():
        yield session


@pytest.fixture
def seeded_tenants(migrator_engine: Engine) -> Iterator[TwoTenants]:
    with Session(migrator_engine) as session, session.begin():
        tenants = create_two_tenants(session)
    try:
        yield tenants
    finally:
        with Session(migrator_engine) as session, session.begin():
            delete_tenants(session, tenants)


@pytest.fixture
def api_app(integration_settings: Settings) -> FastAPI:
    settings = Settings(
        environment="test",
        database_url=integration_settings.database_url,
        migration_database_url=integration_settings.migration_database_url,
        cors_origins=["http://localhost:5173"],
        supabase_url=None,
        supabase_jwt_issuer=None,
        supabase_jwks_url=None,
        demo_enabled=False,
        demo_ip_hash_secret=None,
        log_level="WARNING",
    )
    return create_app(settings)


@pytest.fixture
def api_client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as test_client:
        yield test_client


@pytest.fixture
def delete_workspace(migrator_engine: Engine) -> Iterator[object]:
    def _delete(workspace_id: object) -> None:
        with Session(migrator_engine) as session, session.begin():
            session.execute(delete(Workspace).where(Workspace.id == workspace_id))

    yield _delete
