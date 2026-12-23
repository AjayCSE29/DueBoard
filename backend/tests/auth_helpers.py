from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.auth.jwt import JWTVerifier

ISSUER = "https://project.supabase.co/auth/v1"
JWKS_URL = "https://project.supabase.co/auth/v1/.well-known/jwks.json"
AUDIENCE = "authenticated"


@dataclass(frozen=True)
class KeyPair:
    kid: str
    algorithm: str
    private_key: Any
    public_jwk: dict[str, Any]


def _public_jwk(private_key: Any, kid: str, algorithm: str) -> dict[str, Any]:
    if algorithm == "RS256":
        raw = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key())
    else:
        raw = jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key())
    jwk = json.loads(raw)
    jwk.update({"kid": kid, "alg": algorithm, "use": "sig"})
    return jwk


def rsa_key(kid: str = "rsa-key-1") -> KeyPair:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return KeyPair(kid, "RS256", private_key, _public_jwk(private_key, kid, "RS256"))


def ec_key(kid: str = "ec-key-1") -> KeyPair:
    private_key = ec.generate_private_key(ec.SECP256R1())
    return KeyPair(kid, "ES256", private_key, _public_jwk(private_key, kid, "ES256"))


def token_for(
    key: KeyPair,
    *,
    subject: str | None = str(uuid.uuid4()),
    issuer: str = ISSUER,
    audience: str = AUDIENCE,
    expires_in: int = 300,
    not_before_in: int | None = None,
    kid: str | None = None,
    algorithm: str | None = None,
    include: set[str] | None = None,
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": subject,
        "iss": issuer,
        "aud": audience,
        "iat": now,
        "exp": now + expires_in,
        "role": "authenticated",
    }
    if not_before_in is not None:
        claims["nbf"] = now + not_before_in
    if include is not None:
        claims = {key_name: value for key_name, value in claims.items() if key_name in include}
    return jwt.encode(
        claims,
        key.private_key,
        algorithm=algorithm or key.algorithm,
        headers={"kid": kid or key.kid},
    )


class MockJWKS:
    def __init__(self, keys: list[dict[str, Any]]) -> None:
        self.keys = keys
        self.calls = 0
        self.fail: Exception | None = None
        self.response_override: httpx.Response | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        if self.response_override is not None:
            return self.response_override
        return httpx.Response(200, json={"keys": self.keys})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def verifier(
    mock: MockJWKS,
    *,
    cache_ttl_seconds: int = 300,
    min_refresh_seconds: int = 0,
    clock: Any = time.monotonic,
) -> tuple[JWTVerifier, httpx.AsyncClient]:
    client = mock.client()
    return (
        JWTVerifier(
            issuer=ISSUER,
            jwks_url=JWKS_URL,
            audience=AUDIENCE,
            client=client,
            cache_ttl_seconds=cache_ttl_seconds,
            min_refresh_seconds=min_refresh_seconds,
            clock=clock,
        ),
        client,
    )


def run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)
