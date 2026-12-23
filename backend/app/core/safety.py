from __future__ import annotations

import json
from typing import Any

MAX_SAFE_PAYLOAD_BYTES = 32_768

_SENSITIVE_KEYS = frozenset(
    {
        "access_token",
        "api_key",
        "apikey",
        "authorization",
        "bank_statement",
        "contact_phone",
        "password",
        "phone",
        "prompt",
        "raw_prompt",
        "refresh_token",
        "secret",
        "service_role_key",
        "statement",
        "statement_text",
        "token",
    }
)


class UnsafePayloadError(ValueError):
    """Raised when audit/outbox data could contain sensitive material."""


def _normalized_key(value: str) -> str:
    return value.strip().lower().replace("-", "_")


def _check_keys(value: Any, path: str) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise UnsafePayloadError(f"Sensitive payload key must be a string at {path}.")
            if _normalized_key(key) in _SENSITIVE_KEYS:
                raise UnsafePayloadError(f"Sensitive key {key!r} is not allowed at {path}.")
            _check_keys(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _check_keys(child, f"{path}[{index}]")


def assert_safe_payload(value: Any, *, label: str = "payload") -> None:
    """Reject obvious secrets/PII keys and oversized JSON payloads."""
    if not isinstance(value, dict):
        raise UnsafePayloadError(f"{label} must be a JSON object.")
    _check_keys(value, label)
    try:
        encoded = json.dumps(value, default=str)
    except (TypeError, ValueError) as exc:
        raise UnsafePayloadError(f"{label} is not JSON serializable.") from exc
    if len(encoded.encode("utf-8")) > MAX_SAFE_PAYLOAD_BYTES:
        raise UnsafePayloadError(f"{label} is too large.")
