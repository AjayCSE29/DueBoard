from __future__ import annotations

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.request_context import current_request_id

logger = logging.getLogger(__name__)

DEMO_SEED_VERSION = "demo.v1"
DEMO_LABEL = "Synthetic demo — not real data"
DEMO_TOKENS_BYTES = 32
DEMO_TOKEN_HEADER = "X-Demo-Token"  # noqa: S105


@dataclass(frozen=True, slots=True)
class IssuedDemoSession:
    session_id: str
    workspace_id: str
    expires_at: datetime
    seed_version: str


@dataclass(frozen=True, slots=True)
class ResolvedDemoSession:
    session_id: str
    workspace_id: str
    expires_at: datetime
    seed_version: str


def generate_demo_token() -> str:
    """Generate a 256-bit opaque token. The raw value is returned exactly once."""
    return secrets.token_hex(DEMO_TOKENS_BYTES)


def hash_demo_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def database_now(session: Session) -> datetime:
    """Use the transaction's PostgreSQL clock as the token TTL baseline.

    PostgreSQL ``now()`` is fixed for the transaction and is also what the
    database function compares against. This avoids rejecting a maximum-TTL
    token because the application clock is ahead of the database clock.
    """
    try:
        value = session.scalar(text("SELECT now()"))
    except DBAPIError as exc:
        _log_database_failure("clock", exc)
        raise AppError(
            503,
            "demo_unavailable",
            "The demo is temporarily unavailable.",
        ) from exc
    if not isinstance(value, datetime):
        raise AppError(
            503,
            "demo_unavailable",
            "The demo is temporarily unavailable.",
        )
    return value


def demo_expiry(session: Session, settings: Settings) -> datetime:
    return database_now(session) + timedelta(seconds=settings.demo_token_ttl_seconds)


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def _log_database_failure(operation: str, exc: Exception) -> None:
    logger.error(
        "Demo database operation failed",
        extra={
            "request_id": current_request_id(),
            "operation": operation,
            "error_type": type(exc).__name__,
        },
    )


def issue_demo_session(
    session: Session,
    *,
    token_hash: str,
    expires_at: datetime,
    ip_hash: str,
    settings: Settings,
) -> IssuedDemoSession:
    try:
        row = session.execute(
            text(
                "SELECT session_id, workspace_id, expires_at, seed_version "
                "FROM app.create_demo_session("
                ":token_hash, :expires_at, :ip_hash, :seed_version, "
                ":ip_window_seconds, :ip_limit, :active_limit, :daily_limit)"
            ),
            {
                "token_hash": token_hash,
                "expires_at": expires_at,
                "ip_hash": ip_hash,
                "seed_version": DEMO_SEED_VERSION,
                "ip_window_seconds": settings.demo_issue_window_seconds,
                "ip_limit": settings.demo_issue_per_ip_limit,
                "active_limit": settings.demo_max_active_sessions,
                "daily_limit": settings.demo_daily_limit,
            },
        ).one()
    except DBAPIError as exc:
        if _sqlstate(exc) == "53400":
            retry_after = max(
                1,
                min(
                    settings.demo_issue_window_seconds,
                    settings.demo_token_ttl_seconds,
                ),
            )
            raise AppError(
                429,
                "demo_rate_limited",
                "Too many demo sessions. Try again later.",
                headers={"Retry-After": str(retry_after)},
            ) from exc
        _log_database_failure("issue", exc)
        raise AppError(
            503,
            "demo_unavailable",
            "The demo is temporarily unavailable.",
        ) from exc

    return IssuedDemoSession(
        session_id=str(row[0]),
        workspace_id=str(row[1]),
        expires_at=row[2],
        seed_version=row[3],
    )


def resolve_demo_session(session: Session, token_hash: str) -> ResolvedDemoSession | None:
    try:
        row = session.execute(
            text(
                "SELECT session_id, workspace_id, expires_at, seed_version "
                "FROM app.resolve_demo_session(:token_hash)"
            ),
            {"token_hash": token_hash},
        ).one_or_none()
    except DBAPIError as exc:
        _log_database_failure("resolve", exc)
        raise AppError(
            503,
            "demo_unavailable",
            "The demo is temporarily unavailable.",
        ) from exc

    if row is None:
        return None
    return ResolvedDemoSession(
        session_id=str(row[0]),
        workspace_id=str(row[1]),
        expires_at=row[2],
        seed_version=row[3],
    )


def revoke_demo_session(session: Session, token_hash: str) -> bool:
    try:
        return bool(
            session.scalar(
                text("SELECT app.revoke_demo_session(:token_hash)"),
                {"token_hash": token_hash},
            )
        )
    except DBAPIError as exc:
        _log_database_failure("revoke", exc)
        raise AppError(
            503,
            "demo_unavailable",
            "The demo is temporarily unavailable.",
        ) from exc


def set_demo_context(
    session: Session,
    resolved: ResolvedDemoSession,
    token_hash: str,
) -> None:
    values = {
        "app.current_user_id": "",
        "app.current_demo_session_id": resolved.session_id,
        "app.current_demo_workspace_id": resolved.workspace_id,
        "app.current_demo_token_hash": token_hash,
        "app.current_workspace_id": resolved.workspace_id,
    }
    for name, value in values.items():
        session.execute(
            text("SELECT set_config(:name, :value, true)"),
            {"name": name, "value": value},
        )
