from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.auth.jwt import JWTVerifier
from app.core.config import Settings, get_settings
from app.core.errors import install_exception_handlers
from app.core.middleware import install_request_id_middleware
from app.db import models as _models  # noqa: F401
from app.db.database import Database

logger = logging.getLogger(__name__)


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings if settings is not None else get_settings()
    resolved_settings.validate_startup()
    configure_logging(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(
            resolved_settings.database_url,
            connect_timeout_seconds=resolved_settings.database_connect_timeout_seconds,
        )
        app.state.database = database
        jwks_client: httpx.AsyncClient | None = None
        verifier: JWTVerifier | None = None
        if resolved_settings.supabase_url is not None:
            issuer, jwks_url, audience = resolved_settings.resolved_supabase_auth()
            jwks_client = httpx.AsyncClient(
                timeout=httpx.Timeout(resolved_settings.supabase_jwks_timeout_seconds),
                follow_redirects=False,
            )
            verifier = JWTVerifier(
                issuer=issuer,
                jwks_url=jwks_url,
                audience=audience,
                client=jwks_client,
                cache_ttl_seconds=resolved_settings.supabase_jwks_cache_seconds,
                min_refresh_seconds=resolved_settings.supabase_jwks_min_refresh_seconds,
            )
        app.state.jwt_verifier = verifier
        try:
            yield
        finally:
            if jwks_client is not None:
                await jwks_client.aclose()
            database.dispose()

    docs_enabled = resolved_settings.environment != "production"
    app = FastAPI(
        title="DueBoard API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.request_id_header = resolved_settings.request_id_header
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Demo-Token",
            "X-Forwarded-For",
            resolved_settings.request_id_header,
        ],
        expose_headers=[resolved_settings.request_id_header],
        max_age=600,
    )
    install_request_id_middleware(app, resolved_settings)
    install_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
