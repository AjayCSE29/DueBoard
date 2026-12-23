from __future__ import annotations

import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def test_generates_request_id_when_absent(client: TestClient) -> None:
    response = client.get("/health/live")

    request_id = response.headers.get("X-Request-ID")
    assert request_id is not None
    assert REQUEST_ID_PATTERN.fullmatch(request_id)


def test_echoes_safe_incoming_request_id(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "req-12345678"})

    assert response.headers["X-Request-ID"] == "req-12345678"


def test_replaces_unsafe_incoming_request_id(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "bad request id"})

    request_id = response.headers["X-Request-ID"]
    assert request_id != "bad request id"
    assert REQUEST_ID_PATTERN.fullmatch(request_id)


def test_not_found_uses_error_envelope_and_request_id(client: TestClient) -> None:
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
    assert "does-not-exist" not in response.text


def test_validation_error_envelope_omits_input_values(app: FastAPI) -> None:
    @app.get("/_test/items")
    def items(value: int) -> dict[str, int]:
        return {"value": value}

    with TestClient(app) as client:
        response = client.get("/_test/items", params={"value": "secret-value"})

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"]
    assert "secret-value" not in response.text


def test_unhandled_error_is_redacted(app: FastAPI) -> None:
    @app.get("/_test/boom")
    def boom() -> None:
        raise RuntimeError("internal-password-should-not-leak")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/_test/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert "internal-password-should-not-leak" not in response.text
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]


def test_cors_allows_configured_origin(client: TestClient) -> None:
    response = client.options(
        "/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_unconfigured_origin(client: TestClient) -> None:
    response = client.options(
        "/health/live",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert "access-control-allow-origin" not in response.headers


def test_production_requires_database_url() -> None:
    settings = Settings(environment="production", database_url=None)

    try:
        settings.validate_startup()
    except ValueError as exc:
        assert "DATABASE_URL" in str(exc)
    else:
        raise AssertionError("Production startup without DATABASE_URL must fail.")


def test_rejects_non_postgres_database_url() -> None:
    try:
        Settings(database_url="sqlite:///local.db")
    except ValidationError as exc:
        assert "PostgreSQL" in str(exc)
    else:
        raise AssertionError("Non-PostgreSQL database URLs must be rejected.")


def test_rejects_wildcard_cors_origin() -> None:
    try:
        Settings(cors_origins=["*"])
    except ValidationError as exc:
        assert "CORS" in str(exc)
    else:
        raise AssertionError("Wildcard CORS origins must be rejected.")


def test_supabase_auth_urls_are_derived_from_project_url() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        supabase_url="https://project.supabase.co/",
    )

    assert settings.resolved_supabase_auth() == (
        "https://project.supabase.co/auth/v1",
        "https://project.supabase.co/auth/v1/.well-known/jwks.json",
        "authenticated",
    )


def test_production_requires_supabase_auth_configuration() -> None:
    settings = Settings(
        _env_file=None,
        environment="production",
        database_url="postgresql+psycopg://dueboard_app:secret@db.example/dueboard",
        supabase_url=None,
    )

    try:
        settings.validate_startup()
    except ValueError as exc:
        assert "SUPABASE_URL" in str(exc)
    else:
        raise AssertionError("Production startup without Supabase auth must fail.")
