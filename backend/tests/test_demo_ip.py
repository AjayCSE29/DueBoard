from __future__ import annotations

import ipaddress

import pytest

from app.domain.demo.ip import ClientAddressError, hash_client_ip, resolve_client_ip

TRUSTED = (ipaddress.ip_network("10.0.0.0/8"),)


def test_untrusted_peer_ignores_forwarding_header() -> None:
    assert resolve_client_ip("198.51.100.7", ["203.0.113.9"], TRUSTED) == "198.51.100.7"


def test_trusted_peer_selects_first_untrusted_address_from_trusted_end() -> None:
    assert (
        resolve_client_ip(
            "10.1.2.3",
            ["203.0.113.9, 10.1.2.3"],
            TRUSTED,
        )
        == "203.0.113.9"
    )


def test_ipv6_chain_and_bracketed_address_are_supported() -> None:
    trusted = (ipaddress.ip_network("2001:db8::1/128"),)
    assert resolve_client_ip("2001:db8::1", ["2001:db8::2"], trusted) == "2001:db8::2"
    assert resolve_client_ip("10.1.2.3", ["[2001:db8::2]"], TRUSTED) == "2001:db8::2"


def test_missing_peer_and_malformed_chains_fail_closed() -> None:
    with pytest.raises(ClientAddressError):
        resolve_client_ip(None, [], TRUSTED)
    for value in ("not-an-ip", "203.0.113.9,,10.1.2.3", "203.0.113.9,", "fe80::1%eth0"):
        with pytest.raises(ClientAddressError):
            resolve_client_ip("10.1.2.3", [value], TRUSTED)


def test_ambiguous_or_all_trusted_chains_are_rejected() -> None:
    with pytest.raises(ClientAddressError):
        resolve_client_ip("10.1.2.3", ["203.0.113.9", "198.51.100.7"], TRUSTED)
    with pytest.raises(ClientAddressError):
        resolve_client_ip("10.1.2.3", ["10.2.3.4"], TRUSTED)


def test_ip_hash_is_stable_hmac_and_not_the_raw_value() -> None:
    first = hash_client_ip("203.0.113.9", "a" * 32)
    second = hash_client_ip("203.0.113.9", "a" * 32)
    other = hash_client_ip("203.0.113.9", "b" * 32)

    assert first == second
    assert first != other
    assert len(first) == 64
    assert "203.0.113.9" not in first
