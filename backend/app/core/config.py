from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration loaded from environment variables.

    The database URL is optional in development so liveness can be demonstrated
    without PostgreSQL. Production startup requires it.
    """

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    app_base_url: str = "http://localhost:8000"
    frontend_base_url: str = "http://localhost:5173"
    log_level: str = "INFO"

    database_url: str | None = None
    migration_database_url: str | None = None
    database_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173"],
        description="Explicit browser origins allowed to call the API.",
    )
    request_id_header: str = "X-Request-ID"

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def validate_postgres_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("Database URLs must use PostgreSQL with Psycopg 3.")
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("At least one explicit CORS origin is required.")
        for origin in value:
            parsed = urlsplit(origin)
            if origin == "*" or parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("CORS origins must be explicit http(s) origins.")
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
                raise ValueError("CORS origins must not include a path, query, or fragment.")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in logging.getLevelNamesMapping():
            raise ValueError("LOG_LEVEL must be a valid Python log level.")
        return normalized

    def validate_startup(self) -> None:
        """Fail fast when production configuration is incomplete."""
        if self.environment == "production" and not self.database_url:
            raise ValueError("DATABASE_URL is required when ENVIRONMENT=production.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
