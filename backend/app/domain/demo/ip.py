from __future__ import annotations

import hashlib
import hmac
import ipaddress
from collections.abc import Sequence

MAX_FORWARDED_FOR_HEADER_LENGTH = 4096
MAX_FORWARDED_HOPS = 32

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


class ClientAddressError(ValueError):
    """The request does not contain an unambiguous, well-formed client address."""


def _parse_address(value: str) -> IPAddress:
    candidate = value.strip()
    if not candidate or len(candidate) > 128 or "%" in candidate:
        raise ClientAddressError("Malformed client address.")
    if candidate.startswith("[") or "]" in candidate:
        if not (candidate.startswith("[") and candidate.endswith("]")):
            raise ClientAddressError("Malformed bracketed client address.")
        candidate = candidate[1:-1]
        if not candidate:
            raise ClientAddressError("Malformed bracketed client address.")
    try:
        return ipaddress.ip_address(candidate)
    except ValueError as exc:
        raise ClientAddressError("Malformed client address.") from exc


def _is_trusted(address: IPAddress, trusted_networks: Sequence[IPNetwork]) -> bool:
    return any(address in network for network in trusted_networks)


def resolve_client_ip(
    peer_host: str | None,
    forwarded_for_values: Sequence[str],
    trusted_networks: Sequence[IPNetwork],
) -> str:
    """Resolve the client address without trusting headers from untrusted peers.

    The immediate peer is authoritative unless it belongs to a configured trusted
    proxy network. For trusted peers, the forwarding chain is parsed from the
    trusted end; the first untrusted address is the client. Malformed, missing, or
    ambiguous chains fail closed.
    """
    if peer_host is None:
        raise ClientAddressError("The client address is unavailable.")
    peer = _parse_address(peer_host)

    if not trusted_networks or not _is_trusted(peer, trusted_networks):
        return str(peer)

    if len(forwarded_for_values) > 1:
        raise ClientAddressError("Multiple forwarding headers are ambiguous.")
    if not forwarded_for_values:
        return str(peer)

    raw_header = forwarded_for_values[0]
    if not raw_header or len(raw_header) > MAX_FORWARDED_FOR_HEADER_LENGTH:
        raise ClientAddressError("Malformed forwarding header.")
    parts = [part.strip() for part in raw_header.split(",")]
    if not parts or any(not part for part in parts) or len(parts) > MAX_FORWARDED_HOPS:
        raise ClientAddressError("Malformed forwarding header.")

    chain = [_parse_address(part) for part in parts]
    chain.append(peer)
    for address in reversed(chain):
        if not _is_trusted(address, trusted_networks):
            return str(address)
    raise ClientAddressError("The forwarding chain contains no untrusted client address.")


def hash_client_ip(client_ip: str, secret: str) -> str:
    """Return the HMAC-SHA256 rate-limit identifier; the raw IP is never stored."""
    return hmac.new(
        secret.encode("utf-8"),
        client_ip.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
