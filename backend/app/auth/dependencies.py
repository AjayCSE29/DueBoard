from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.jwt import JWTVerifier
from app.auth.types import AuthenticatedUser, AuthenticationError, AuthUnavailableError
from app.core.errors import AppError

_bearer = HTTPBearer(auto_error=False)


def get_jwt_verifier(request: Request) -> JWTVerifier | None:
    verifier = getattr(request.app.state, "jwt_verifier", None)
    if isinstance(verifier, JWTVerifier):
        return verifier
    return None


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[JWTVerifier | None, Depends(get_jwt_verifier)],
) -> AuthenticatedUser:
    if request.headers.get("x-demo-token") is not None:
        raise AppError(401, "unauthorized", "Authentication failed.")
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(401, "unauthorized", "Authentication is required.")
    if verifier is None:
        raise AppError(
            503,
            "auth_unavailable",
            "Authentication is temporarily unavailable.",
        )

    try:
        return await verifier.verify(credentials.credentials)
    except AuthenticationError as exc:
        raise AppError(401, "unauthorized", "Authentication failed.") from exc
    except AuthUnavailableError as exc:
        raise AppError(
            503,
            "auth_unavailable",
            "Authentication is temporarily unavailable.",
        ) from exc


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]
