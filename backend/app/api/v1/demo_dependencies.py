from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_database
from app.core.config import Settings
from app.core.errors import AppError
from app.db.database import Database
from app.domain.demo.service import (
    DEMO_TOKEN_HEADER,
    hash_demo_token,
    resolve_demo_session,
    set_demo_context,
)


@dataclass(frozen=True, slots=True)
class DemoAuthenticatedSession:
    session: Session
    expires_at: datetime
    seed_version: str


def get_app_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise AppError(
            503,
            "demo_unavailable",
            "The demo is temporarily unavailable.",
        )
    return settings


def require_demo_enabled(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Settings:
    if not settings.demo_enabled:
        raise AppError(503, "demo_unavailable", "The demo is not available.")
    return settings


def reject_bearer_authentication(request: Request) -> None:
    if request.headers.get("authorization") is not None:
        raise AppError(
            401,
            "demo_unauthorized",
            "The demo session is invalid or has expired.",
        )


def get_demo_token(
    request: Request,
    settings: Annotated[Settings, Depends(require_demo_enabled)],
) -> str:
    reject_bearer_authentication(request)
    values = request.headers.getlist(DEMO_TOKEN_HEADER.lower())
    if len(values) != 1:
        raise AppError(
            401,
            "demo_unauthorized",
            "The demo session is invalid or has expired.",
        )
    token = values[0].strip()
    if not token or len(token) > 256:
        raise AppError(
            401,
            "demo_unauthorized",
            "The demo session is invalid or has expired.",
        )
    return token


def get_demo_session_context(
    token: Annotated[str, Depends(get_demo_token)],
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[DemoAuthenticatedSession]:
    token_hash = hash_demo_token(token)
    with database.session() as session, session.begin():
        resolved = resolve_demo_session(session, token_hash)
        if resolved is None:
            raise AppError(
                401,
                "demo_unauthorized",
                "The demo session is invalid or has expired.",
            )
        set_demo_context(session, resolved, token_hash)
        yield DemoAuthenticatedSession(
            session=session,
            expires_at=resolved.expires_at,
            seed_version=resolved.seed_version,
        )
