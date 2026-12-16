import ipaddress
import socket
import time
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
ASCII_CONTROL_MIN: int = 32
ASCII_DEL: int = 127
DNS_CACHE_TTL_SECONDS: float = 30.0
DNS_CACHE_MAX_ENTRIES: int = 512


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


class CachedAddressResolver:
    def __init__(
        self,
        resolver: AddressResolver | None = None,
        *,
        ttl_seconds: float = DNS_CACHE_TTL_SECONDS,
        max_entries: int = DNS_CACHE_MAX_ENTRIES,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._resolver: AddressResolver = resolve_host_addresses if resolver is None else resolver
        self._ttl_seconds = ttl_seconds
        self._max_entries = max(1, max_entries)
        self._clock: Callable[[], float] = time.monotonic if clock is None else clock
        self._cache: dict[tuple[str, int], tuple[tuple[str, ...], float]] = {}

    def _evict_if_full(self, now: float) -> None:
        if len(self._cache) < self._max_entries:
            return
        expired = [key for key, (_, expiry) in self._cache.items() if expiry <= now]
        for key in expired:
            del self._cache[key]
        if len(self._cache) >= self._max_entries:
            oldest_key = next(iter(self._cache))
            del self._cache[oldest_key]

    def __call__(self, host: str, port: int) -> tuple[str, ...]:
        now = self._clock()
        key = (host.lower(), port)
        entry = self._cache.get(key)
        if entry is not None and entry[1] > now:
            return entry[0]
        if entry is not None:
            del self._cache[key]
        addresses = self._resolver(host, port)
        if addresses and self._ttl_seconds > 0.0:
            self._evict_if_full(now)
            self._cache[key] = (addresses, now + self._ttl_seconds)
        return addresses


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


def _has_control_chars(text: str) -> bool:
    return any(ord(char) < ASCII_CONTROL_MIN or ord(char) == ASCII_DEL for char in text)


def _parse_split_url(url: str) -> SplitResult | DestinationCheck:
    if _has_control_chars(url):
        return DestinationCheck(allowed=False, reason="Destination URL contains control characters")
    try:
        return urlsplit(url)
    except ValueError:
        return DestinationCheck(allowed=False, reason="Destination URL is malformed")


def _extract_host_and_port(url: str) -> tuple[str, int] | DestinationCheck:
    parsed = _parse_split_url(url)
    if isinstance(parsed, DestinationCheck):
        return parsed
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
