from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import get_database
from app.api.v1.demo_dependencies import (
    DemoAuthenticatedSession,
    get_app_settings,
    get_demo_session_context,
    get_demo_token,
    reject_bearer_authentication,
    require_demo_enabled,
)
from app.api.v1.demo_schemas import DemoSessionResponse, DemoSessionStatusResponse
from app.core.config import Settings
from app.core.errors import AppError
from app.db.database import Database
from app.domain.demo.ip import ClientAddressError, hash_client_ip, resolve_client_ip
from app.domain.demo.service import (
    DEMO_LABEL,
    demo_expiry,
    generate_demo_token,
    hash_demo_token,
    issue_demo_session,
    resolve_demo_session,
    revoke_demo_session,
    set_demo_context,
)

router = APIRouter(prefix="/demo", tags=["demo"])


def _client_ip_hash(request: Request, settings: Settings) -> str:
    secret = settings.demo_ip_hash_secret
    if secret is None:
        raise AppError(503, "demo_unavailable", "The demo is not available.")
    try:
        client_ip = resolve_client_ip(
            request.client.host if request.client is not None else None,
            request.headers.getlist("x-forwarded-for"),
            settings.trusted_demo_proxy_networks(),
        )
    except ClientAddressError as exc:
        raise AppError(
            400,
            "demo_request_invalid",
            "The demo request could not be processed.",
        ) from exc
    return hash_client_ip(client_ip, secret.get_secret_value())


def _issued_response(
    token: str, issued_expires_at: datetime, seed_version: str
) -> DemoSessionResponse:
    return DemoSessionResponse(
        token=token,
        expires_at=issued_expires_at,
        seed_version=seed_version,
        label=DEMO_LABEL,
    )


@router.post("/sessions", response_model=DemoSessionResponse, status_code=201)
def create_demo_session_endpoint(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(require_demo_enabled)],
    database: Annotated[Database, Depends(get_database)],
) -> DemoSessionResponse:
    reject_bearer_authentication(request)
    ip_hash = _client_ip_hash(request, settings)
    token = generate_demo_token()

    with database.session() as session, session.begin():
        expires_at = demo_expiry(session, settings)
        issued = issue_demo_session(
            session,
            token_hash=hash_demo_token(token),
            expires_at=expires_at,
            ip_hash=ip_hash,
            settings=settings,
        )

    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return _issued_response(token, issued.expires_at, issued.seed_version)


@router.get("/session", response_model=DemoSessionStatusResponse)
def get_demo_session_endpoint(
    context: Annotated[DemoAuthenticatedSession, Depends(get_demo_session_context)],
) -> DemoSessionStatusResponse:
    return DemoSessionStatusResponse(
        expires_at=context.expires_at,
        seed_version=context.seed_version,
        label=DEMO_LABEL,
        active=True,
    )


@router.delete("/session", status_code=204, response_class=Response)
def delete_demo_session_endpoint(
    token: Annotated[str, Depends(get_demo_token)],
    database: Annotated[Database, Depends(get_database)],
) -> Response:
    with database.session() as session, session.begin():
        revoke_demo_session(session, hash_demo_token(token))
    return Response(status_code=204)


@router.post("/session/reset", response_model=DemoSessionResponse, status_code=201)
def reset_demo_session_endpoint(
    request: Request,
    response: Response,
    token: Annotated[str, Depends(get_demo_token)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    database: Annotated[Database, Depends(get_database)],
) -> DemoSessionResponse:
    ip_hash = _client_ip_hash(request, settings)
    old_token_hash = hash_demo_token(token)
    new_token = generate_demo_token()

    with database.session() as session, session.begin():
        expires_at = demo_expiry(session, settings)
        resolved = resolve_demo_session(session, old_token_hash)
        if resolved is None:
            raise AppError(
                401,
                "demo_unauthorized",
                "The demo session is invalid or has expired.",
            )
        set_demo_context(session, resolved, old_token_hash)
        if not revoke_demo_session(session, old_token_hash):
            raise AppError(
                401,
                "demo_unauthorized",
                "The demo session is invalid or has expired.",
            )
        issued = issue_demo_session(
            session,
            token_hash=hash_demo_token(new_token),
            expires_at=expires_at,
            ip_hash=ip_hash,
            settings=settings,
        )

    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return _issued_response(new_token, issued.expires_at, issued.seed_version)
