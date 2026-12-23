from __future__ import annotations

import ipaddress
import logging
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration loaded from environment variables.

    The database URL is optional in development so liveness can be demonstrated
    without PostgreSQL. Production startup requires it and a Supabase project
    configuration.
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
    demo_cleanup_database_url: str | None = None
    database_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)

    demo_enabled: bool = False
    demo_token_ttl_seconds: int = Field(default=1800, ge=1, le=1800)
    demo_ip_hash_secret: SecretStr | None = None
    demo_trusted_proxy_cidrs: list[str] = Field(default_factory=list)
    demo_issue_window_seconds: int = Field(default=900, ge=1, le=900)
    demo_issue_per_ip_limit: int = Field(default=5, ge=1, le=5)
    demo_max_active_sessions: int = Field(default=50, ge=1, le=50)
    demo_daily_limit: int = Field(default=500, ge=1, le=500)

    supabase_url: str | None = None
    supabase_jwt_issuer: str | None = None
    supabase_jwks_url: str | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_jwks_timeout_seconds: int = Field(default=5, ge=1, le=30)
    supabase_jwks_cache_seconds: int = Field(default=300, ge=1, le=3600)
    supabase_jwks_min_refresh_seconds: int = Field(default=10, ge=0, le=300)

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173"],
        description="Explicit browser origins allowed to call the API.",
    )
    request_id_header: str = "X-Request-ID"

    @field_validator("database_url", "migration_database_url", "demo_cleanup_database_url")
    @classmethod
    def validate_postgres_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("Database URLs must use PostgreSQL with Psycopg 3.")
        return value

    @field_validator("demo_ip_hash_secret")
    @classmethod
    def validate_demo_ip_hash_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        if len(value.get_secret_value()) < 32:
            raise ValueError("DEMO_IP_HASH_SECRET must be at least 32 characters.")
        return value

    @field_validator("demo_trusted_proxy_cidrs")
    @classmethod
    def validate_demo_trusted_proxy_cidrs(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        for item in value:
            try:
                normalized.append(str(ipaddress.ip_network(item, strict=False)))
            except ValueError as exc:
                raise ValueError(
                    "DEMO_TRUSTED_PROXY_CIDRS must contain valid IPv4/IPv6 CIDRs."
                ) from exc
        return normalized

    @field_validator("supabase_url", "supabase_jwt_issuer", "supabase_jwks_url")
    @classmethod
    def validate_https_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Supabase URLs must be absolute HTTPS URLs.")
        return value.rstrip("/")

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

    def resolved_supabase_auth(self) -> tuple[str, str, str]:
        """Return the trusted issuer, JWKS URL, and audience.

        Explicit issuer/JWKS settings are validated against SUPABASE_URL so the
        application never fetches keys from an unrelated origin.
        """
        if not self.supabase_url:
            raise ValueError("SUPABASE_URL is required for authentication.")
        project = urlsplit(self.supabase_url)
        origin = f"{project.scheme}://{project.netloc}"
        if project.path not in {"", "/"} or project.query or project.fragment:
            raise ValueError("SUPABASE_URL must not include a path, query, or fragment.")

        derived_issuer = f"{origin}/auth/v1"
        derived_jwks = f"{derived_issuer}/.well-known/jwks.json"
        issuer = self.supabase_jwt_issuer or derived_issuer
        jwks_url = self.supabase_jwks_url or derived_jwks

        issuer_parts = urlsplit(issuer)
        jwks_parts = urlsplit(jwks_url)
        if (
            f"{issuer_parts.scheme}://{issuer_parts.netloc}" != origin
            or issuer_parts.path.rstrip("/") != "/auth/v1"
            or issuer_parts.query
            or issuer_parts.fragment
        ):
            raise ValueError("SUPABASE_JWT_ISSUER must match SUPABASE_URL/auth/v1.")
        if (
            f"{jwks_parts.scheme}://{jwks_parts.netloc}" != origin
            or jwks_parts.path != "/auth/v1/.well-known/jwks.json"
            or jwks_parts.query
            or jwks_parts.fragment
        ):
            raise ValueError(
                "SUPABASE_JWKS_URL must match SUPABASE_URL/auth/v1/.well-known/jwks.json."
            )
        if not self.supabase_jwt_audience:
            raise ValueError("SUPABASE_JWT_AUDIENCE must not be empty.")
        return issuer, jwks_url, self.supabase_jwt_audience

    def trusted_demo_proxy_networks(
        self,
    ) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        return tuple(
            ipaddress.ip_network(item, strict=False) for item in self.demo_trusted_proxy_cidrs
        )

    def validate_startup(self) -> None:
        """Fail fast when production or enabled-demo configuration is incomplete."""
        if self.environment == "production" and not self.database_url:
            raise ValueError("DATABASE_URL is required when ENVIRONMENT=production.")
        if self.environment == "production" or self.supabase_url is not None:
            self.resolved_supabase_auth()
        if self.demo_enabled and self.demo_ip_hash_secret is None:
            raise ValueError("DEMO_IP_HASH_SECRET is required when DEMO_ENABLED=true.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
