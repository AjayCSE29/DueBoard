from __future__ import annotations

import uuid

import httpx
import jwt
import pytest

from app.auth.jwt import JWTVerifier
from app.auth.types import AuthenticationError, AuthUnavailableError
from tests.auth_helpers import (
    AUDIENCE,
    ISSUER,
    MockJWKS,
    ec_key,
    rsa_key,
    run,
    token_for,
    verifier,
)


def _verify(verifier_instance: JWTVerifier, client: httpx.AsyncClient, token: str) -> object:
    del client
    return run(verifier_instance.verify(token))


@pytest.mark.parametrize("key_factory", [ec_key, rsa_key])
def test_valid_asymmetric_tokens(key_factory: object) -> None:
    key = key_factory()  # type: ignore[operator]
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)
    subject = uuid.uuid4()

    user = _verify(verifier_instance, client, token_for(key, subject=str(subject)))

    assert user.user_id == subject  # type: ignore[attr-defined]
    assert mock.calls == 1


def test_expired_token_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token_for(key, expires_in=-60))


def test_not_yet_valid_token_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token_for(key, not_before_in=60))


def test_invalid_signature_is_rejected() -> None:
    key = ec_key()
    other_key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)
    token = token_for(other_key, kid=key.kid)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token)


def test_wrong_issuer_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token_for(key, issuer="https://evil.example/auth/v1"))


def test_wrong_audience_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token_for(key, audience="anon"))


def test_missing_subject_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": 1,
            "exp": 9_999_999_999,
        },
        key.private_key,
        algorithm=key.algorithm,
        headers={"kid": key.kid},
    )

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token)


def test_invalid_uuid_subject_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token_for(key, subject="not-a-uuid"))


def test_unknown_key_id_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token_for(key, kid="unknown-kid"))


def test_key_rotation_refreshes_jwks() -> None:
    first = ec_key("rotation-1")
    second = ec_key("rotation-2")
    mock = MockJWKS([first.public_jwk])
    verifier_instance, client = verifier(mock, min_refresh_seconds=0)
    first_user = _verify(verifier_instance, client, token_for(first))
    assert first_user.user_id  # type: ignore[attr-defined]

    mock.keys = [first.public_jwk, second.public_jwk]
    second_user = run(verifier_instance.verify(token_for(second)))

    assert second_user.user_id  # type: ignore[attr-defined]
    assert mock.calls == 2


def test_hs256_is_rejected() -> None:
    mock = MockJWKS([])
    verifier_instance, client = verifier(mock)
    token = jwt.encode(
        {"sub": str(uuid.uuid4())}, "x" * 64, algorithm="HS256", headers={"kid": "x"}
    )

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token)
    assert mock.calls == 0


def test_alg_none_is_rejected() -> None:
    mock = MockJWKS([])
    verifier_instance, client = verifier(mock)
    token = jwt.encode({"sub": str(uuid.uuid4())}, key=None, algorithm="none", headers={"kid": "x"})

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token)
    assert mock.calls == 0


def test_jwks_timeout_is_safe() -> None:
    mock = MockJWKS([])
    mock.fail = httpx.ConnectTimeout("timeout")
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthUnavailableError):
        _verify(verifier_instance, client, token_for(ec_key()))


def test_malformed_jwks_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    mock.response_override = httpx.Response(200, content=b"not-json")
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthUnavailableError):
        _verify(verifier_instance, client, token_for(key))


@pytest.mark.parametrize("body", [{"keys": []}, {"keys": "nope"}, []])
def test_jwks_without_usable_keys_is_rejected(body: object) -> None:
    mock = MockJWKS([])
    mock.handler = lambda request: httpx.Response(200, json=body)  # type: ignore[method-assign]
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthUnavailableError):
        _verify(verifier_instance, client, token_for(ec_key()))


def test_jwks_cache_avoids_repeated_network_calls() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)

    async def _inner() -> None:
        try:
            await verifier_instance.verify(token_for(key))
            await verifier_instance.verify(token_for(key))
        finally:
            await client.aclose()

    run(_inner())
    assert mock.calls == 1


def test_jwks_cache_expiry_refreshes() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    current = [1000.0]

    def clock() -> float:
        return current[0]

    verifier_instance, client = verifier(mock, cache_ttl_seconds=10, clock=clock)

    async def _inner() -> None:
        try:
            await verifier_instance.verify(token_for(key))
            current[0] += 11
            await verifier_instance.verify(token_for(key))
        finally:
            await client.aclose()

    run(_inner())
    assert mock.calls == 2


def test_malformed_token_is_rejected() -> None:
    mock = MockJWKS([])
    verifier_instance, client = verifier(mock)

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, "not.a.jwt")


def test_missing_kid_is_rejected() -> None:
    key = ec_key()
    mock = MockJWKS([key.public_jwk])
    verifier_instance, client = verifier(mock)
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "iss": ISSUER, "aud": AUDIENCE, "iat": 1, "exp": 9_999_999_999},
        key.private_key,
        algorithm=key.algorithm,
    )

    with pytest.raises(AuthenticationError):
        _verify(verifier_instance, client, token)


def test_config_validation_rejects_untrusted_jwks_origin() -> None:
    with pytest.raises(ValueError):
        from app.core.config import Settings

        Settings(
            environment="test",
            supabase_url="https://project.supabase.co",
            supabase_jwks_url="https://evil.example/auth/v1/.well-known/jwks.json",
            _env_file=None,
        ).resolved_supabase_auth()
