from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domain.idempotency.models import IdempotencyKey

MIN_KEY_LENGTH = 8
MAX_KEY_LENGTH = 128


def normalize_idempotency_key(key: str) -> str:
    cleaned = key.strip()
    if len(cleaned) < MIN_KEY_LENGTH or len(cleaned) > MAX_KEY_LENGTH:
        raise AppError(
            422,
            "validation_error",
            f"Idempotency-Key must be between {MIN_KEY_LENGTH} and {MAX_KEY_LENGTH} characters.",
        )
    return cleaned


def canonical_request_hash(payload: Mapping[str, object]) -> str:
    encoded = json.dumps(
        dict(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def lock_idempotency_key(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    key: str,
) -> None:
    """Serialize all operations for one workspace-scoped idempotency key."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": f"idempotency:{workspace_id}:{key}"},
    )


def get_idempotency_key(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    key: str,
) -> IdempotencyKey | None:
    return session.scalar(
        select(IdempotencyKey)
        .where(
            IdempotencyKey.workspace_id == workspace_id,
            IdempotencyKey.key == key,
        )
        .with_for_update()
    )


def save_idempotency_response(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    key: str,
    endpoint: str,
    request_hash: str,
    response_status: int,
    response_body: dict[str, Any],
    expires_at: datetime,
) -> IdempotencyKey:
    record = IdempotencyKey(
        workspace_id=workspace_id,
        key=key,
        endpoint=endpoint,
        request_hash=request_hash,
        response_status=response_status,
        response_body=response_body,
        expires_at=expires_at,
    )
    session.add(record)
    session.flush()
    return record
