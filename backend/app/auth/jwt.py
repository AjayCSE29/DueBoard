from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from jwt.exceptions import PyJWTError

from app.auth.types import AuthenticatedUser, AuthenticationError, AuthUnavailableError

SUPPORTED_ALGORITHMS = frozenset({"ES256", "RS256"})
MAX_JWKS_KEYS = 32


@dataclass(frozen=True, slots=True)
class _CachedJWKS:
    keys: dict[str, dict[str, Any]]
    fetched_at: float


class JWTVerifier:
    """Verify Supabase access tokens against a trusted, cached JWKS."""

    def __init__(
        self,
        *,
        issuer: str,
        jwks_url: str,
        audience: str,
        client: httpx.AsyncClient,
        cache_ttl_seconds: int = 300,
        min_refresh_seconds: int = 10,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._issuer = issuer
        self._jwks_url = jwks_url
        self._audience = audience
        self._client = client
        self._cache_ttl_seconds = cache_ttl_seconds
        self._min_refresh_seconds = min_refresh_seconds
        self._clock = clock
        self._cache: _CachedJWKS | None = None
        self._last_refresh: float | None = None
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> AuthenticatedUser:
        if not token or not isinstance(token, str):
            raise AuthenticationError("Missing token")

        try:
            header = jwt.get_unverified_header(token)
        except PyJWTError as exc:
            raise AuthenticationError("Malformed token header") from exc

        algorithm = header.get("alg")
        key_id = header.get("kid")
        if not isinstance(algorithm, str) or algorithm not in SUPPORTED_ALGORITHMS:
            raise AuthenticationError("Unsupported signing algorithm")
        if not isinstance(key_id, str) or not key_id or len(key_id) > 256:
            raise AuthenticationError("Missing or invalid key id")

        jwk = await self._lookup_jwk(key_id)
        try:
            key = jwt.PyJWK(jwk, algorithm=algorithm).key
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
                leeway=5,
            )
        except (PyJWTError, ValueError, TypeError) as exc:
            raise AuthenticationError("Token verification failed") from exc

        subject = claims.get("sub")
        if not isinstance(subject, str):
            raise AuthenticationError("Token subject is missing")
        try:
            user_id = uuid.UUID(subject)
        except (ValueError, AttributeError) as exc:
            raise AuthenticationError("Token subject is not a UUID") from exc
        return AuthenticatedUser(user_id=user_id)

    async def _lookup_jwk(self, key_id: str) -> dict[str, Any]:
        now = self._clock()
        cached = self._cache
        if cached is not None and now - cached.fetched_at < self._cache_ttl_seconds:
            cached_key = cached.keys.get(key_id)
            if cached_key is not None:
                return cached_key
            if (
                self._last_refresh is not None
                and now - self._last_refresh < self._min_refresh_seconds
            ):
                raise AuthenticationError("Unknown signing key")
            await self._refresh()
        else:
            await self._refresh()

        cached = self._cache
        if cached is None:
            raise AuthUnavailableError("JWKS is unavailable")
        key = cached.keys.get(key_id)
        if key is None:
            raise AuthenticationError("Unknown signing key")
        return key

    async def _refresh(self) -> None:
        async with self._lock:
            now = self._clock()
            if (
                self._cache is not None
                and now - self._cache.fetched_at < self._cache_ttl_seconds
                and self._last_refresh is not None
                and now - self._last_refresh < self._min_refresh_seconds
            ):
                return

            try:
                response = await self._client.get(
                    self._jwks_url,
                    headers={"Accept": "application/json"},
                )
            except httpx.HTTPError as exc:
                raise AuthUnavailableError("JWKS request failed") from exc

            if response.status_code != 200:
                raise AuthUnavailableError("JWKS endpoint did not return 200")

            try:
                payload = response.json()
            except ValueError as exc:
                raise AuthUnavailableError("JWKS response is not JSON") from exc

            raw_keys = payload.get("keys") if isinstance(payload, dict) else None
            if not isinstance(raw_keys, list) or not raw_keys:
                raise AuthUnavailableError("JWKS response has no keys")

            validated: dict[str, dict[str, Any]] = {}
            for entry in raw_keys[:MAX_JWKS_KEYS]:
                if not isinstance(entry, dict):
                    continue
                key_id = entry.get("kid")
                algorithm = entry.get("alg")
                use = entry.get("use")
                if (
                    not isinstance(key_id, str)
                    or not key_id
                    or key_id in validated
                    or not isinstance(algorithm, str)
                    or algorithm not in SUPPORTED_ALGORITHMS
                    or use not in (None, "sig")
                ):
                    continue
                try:
                    jwt.PyJWK(entry, algorithm=algorithm)
                except (PyJWTError, ValueError, TypeError):
                    continue
                validated[key_id] = entry

            if not validated:
                raise AuthUnavailableError("JWKS contains no supported keys")

            self._cache = _CachedJWKS(keys=validated, fetched_at=now)
            self._last_refresh = now
