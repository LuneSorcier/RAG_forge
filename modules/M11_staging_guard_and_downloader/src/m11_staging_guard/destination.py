import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import SplitResult, urlsplit

from m11_staging_guard.contracts import DestinationPolicy

type AddressResolver = Callable[[str, int], tuple[str, ...]]
type ParsedAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})
DEFAULT_HTTP_PORT: int = 80
DEFAULT_HTTPS_PORT: int = 443
MIN_PORT: int = 1
MAX_PORT: int = 65535


@dataclass(frozen=True)
class DestinationCheck:
    allowed: bool
    reason: str | None = None


def resolve_host_addresses(host: str, port: int) -> tuple[str, ...]:
    records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses: list[str] = []
    for record in records:
        sockaddr = record[4]
        address_text = str(sockaddr[0])
        if address_text not in addresses:
            addresses.append(address_text)
    return tuple(addresses)


def _extract_port(parsed: SplitResult, scheme: str) -> int | DestinationCheck:
    try:
        explicit_port = parsed.port
    except ValueError:
        return DestinationCheck(allowed=False, reason="Destination URL has an invalid port")
    default_port = DEFAULT_HTTPS_PORT if scheme == "https" else DEFAULT_HTTP_PORT
    effective_port = default_port if explicit_port is None else explicit_port
    if effective_port < MIN_PORT or effective_port > MAX_PORT:
        return DestinationCheck(allowed=False, reason="Destination port is out of range")
    return effective_port


def _extract_host_and_port(url: str) -> tuple[str, int] | DestinationCheck:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return DestinationCheck(allowed=False, reason="Destination URL is malformed")
    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        return DestinationCheck(allowed=False, reason=f"Disallowed URL scheme: {scheme or 'empty'}")
    hostname = parsed.hostname
    if not hostname:
        return DestinationCheck(allowed=False, reason="Destination URL is missing a host")
    port_result = _extract_port(parsed, scheme)
    return port_result if isinstance(port_result, DestinationCheck) else (hostname, port_result)


def _normalize_ip(address_text: str) -> ParsedAddress | None:
    stripped = address_text.split("%", maxsplit=1)[0]
    try:
        parsed = ipaddress.ip_address(stripped)
    except ValueError:
        return None
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return parsed.ipv4_mapped
    return parsed


def _is_address_permitted(address: ParsedAddress, port: int, policy: DestinationPolicy) -> bool:
    if address.is_loopback:
        return port in policy.allowed_loopback_ports
    blocked = (
        address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or not address.is_global
    )
    return not blocked


def _check_resolved_addresses(
    hostname: str,
    effective_port: int,
    addresses: tuple[str, ...],
    policy: DestinationPolicy,
) -> DestinationCheck:
    if not addresses:
        return DestinationCheck(allowed=False, reason=f"Host {hostname} resolved to no addresses")
    for address_text in addresses:
        parsed = _normalize_ip(address_text)
        if parsed is None:
            return DestinationCheck(allowed=False, reason="Resolved address is not a valid IP")
        if not _is_address_permitted(parsed, effective_port, policy):
            return DestinationCheck(
                allowed=False,
                reason=f"Destination refused: {hostname} resolves to private or restricted network",
            )
    return DestinationCheck(allowed=True)


def validate_destination(
    url: str,
    policy: DestinationPolicy,
    resolver: AddressResolver = resolve_host_addresses,
) -> DestinationCheck:
    extracted = _extract_host_and_port(url)
    if isinstance(extracted, DestinationCheck):
        return extracted
    hostname, effective_port = extracted
    try:
        addresses = resolver(hostname, effective_port)
    except OSError:
        return DestinationCheck(allowed=False, reason=f"Could not resolve host {hostname}")
    return _check_resolved_addresses(hostname, effective_port, addresses, policy)
