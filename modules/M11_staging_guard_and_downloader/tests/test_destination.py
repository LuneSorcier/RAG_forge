import ipaddress
import socket

import pytest

from m11_staging_guard.contracts import DestinationPolicy
from m11_staging_guard.destination import validate_destination


def test_allows_public_ip_and_explicitly_allowed_loopback_port() -> None:
    policy = DestinationPolicy(user_agent="Test/1.0", allowed_loopback_ports=(18080,))

    public_check = validate_destination(
        "https://example.org/doc.pdf",
        policy,
        resolver=lambda _host, _port: ("93.184.216.34",),
    )
    assert public_check.allowed is True

    loopback_check = validate_destination(
        "http://127.0.0.1:18080/doc.pdf",
        policy,
        resolver=lambda _host, _port: ("127.0.0.1",),
    )
    assert loopback_check.allowed is True

    ipv6_loopback = validate_destination(
        "http://[::1]:18080/doc.pdf",
        policy,
        resolver=lambda _host, _port: ("::1",),
    )
    assert ipv6_loopback.allowed is True


@pytest.mark.parametrize(
    ("url", "resolved_ips"),
    [
        ("http://127.0.0.1:9999/secret", ("127.0.0.1",)),
        ("http://localhost:80/secret", ("127.0.0.1", "::1")),
        ("http://192.168.1.10/paper.pdf", ("192.168.1.10",)),
        ("http://10.0.0.5/internal.pdf", ("10.0.0.5",)),
        ("http://172.16.0.1/internal.pdf", ("172.16.0.1",)),
        ("http://169.254.169.254/latest/meta-data/", ("169.254.169.254",)),
        ("http://224.0.0.1/multicast", ("224.0.0.1",)),
        ("http://240.0.0.1/reserved", ("240.0.0.1",)),
        ("http://0.0.0.0/unspec", (str(ipaddress.IPv4Address(0)),)),
        ("http://[::ffff:127.0.0.1]:9999/mapped", ("::ffff:127.0.0.1",)),
        ("http://[::ffff:192.168.1.10]/mapped", ("::ffff:192.168.1.10",)),
        ("http://mixed.example.org/file.pdf", ("93.184.216.34", "192.168.1.10")),
    ],
)
def test_refuses_loopback_private_link_local_multicast_and_reserved(
    url: str,
    resolved_ips: tuple[str, ...],
) -> None:
    policy = DestinationPolicy(user_agent="Test/1.0", allowed_loopback_ports=(18080,))
    result = validate_destination(url, policy, resolver=lambda _host, _port: resolved_ips)
    assert result.allowed is False
    assert result.reason is not None


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.org/file.pdf",
        "http:///no-host",
        "http://example.org:99999/bad-port",
    ],
)
def test_refuses_disallowed_schemes_and_malformed_urls(bad_url: str) -> None:
    policy = DestinationPolicy(user_agent="Test/1.0")
    result = validate_destination(bad_url, policy, resolver=lambda _host, _port: ("93.184.216.34",))
    assert result.allowed is False
    assert result.reason is not None


def test_refuses_when_dns_resolution_fails() -> None:
    policy = DestinationPolicy(user_agent="Test/1.0")

    def _fail_resolve(_host: str, _port: int) -> tuple[str, ...]:
        raise socket.gaierror

    result = validate_destination("https://does-not-resolve.invalid/doc.pdf", policy, _fail_resolve)
    assert result.allowed is False
    assert result.reason is not None
