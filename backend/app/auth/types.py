from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """The only identity exposed to endpoints: a verified subject UUID."""

    user_id: uuid.UUID


class AuthenticationError(Exception):
    """The bearer token is missing, malformed, or fails verification."""


class AuthUnavailableError(Exception):
    """The identity provider's JWKS cannot currently be used safely."""
