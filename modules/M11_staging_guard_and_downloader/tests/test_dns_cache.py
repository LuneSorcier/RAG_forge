import socket
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    NoExtendedAccess,
    StagingSettings,
    TargetLink,
)
from m11_staging_guard.destination import (
    CachedAddressResolver,
    resolve_host_addresses,
    validate_destination,
)
from m11_staging_guard.selftest.server import StagingTestServer


def test_cached_resolver_caches_success_case_insensitively_and_never_caches_errors() -> None:
    calls: list[tuple[str, int]] = []
    state = {"attempt": 0}

    def _fake_resolve(host: str, port: int) -> tuple[str, ...]:
        calls.append((host, port))
        state["attempt"] += 1
        if host.lower() == "flaky.example" and state["attempt"] == 1:
            raise socket.gaierror("nxdomain")
        if host.lower() == "empty.example" and state["attempt"] == 3:
            return ()
        return ("93.184.216.34",)

    policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
    cached = CachedAddressResolver(_fake_resolve)

    assert validate_destination("https://flaky.example/a.pdf", policy, cached).allowed is False
    assert validate_destination("https://FLAKY.EXAMPLE/b.pdf", policy, cached).allowed is True
    assert validate_destination("https://flaky.example/c.pdf", policy, cached).allowed is True
    assert len(calls) == 2

    assert validate_destination("https://empty.example/1.pdf", policy, cached).allowed is False
    assert validate_destination("https://empty.example/2.pdf", policy, cached).allowed is True
    assert len(calls) == 4


def test_cached_dns_cannot_bypass_ssrf_policy_or_port_restrictions() -> None:
    calls: list[tuple[str, int]] = []

    def _loopback_resolver(host: str, port: int) -> tuple[str, ...]:
        calls.append((host, port))
        return ("127.0.0.1",)

    cached = CachedAddressResolver(_loopback_resolver)
    allow_8080 = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(8080,))
    deny_all_loopback = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=())

    assert validate_destination("http://local.test:8080/a.pdf", allow_8080, cached).allowed is True
    assert (
        validate_destination("http://local.test:8080/a.pdf", deny_all_loopback, cached).allowed
        is False
    )
    assert validate_destination("http://local.test:9090/b.pdf", allow_8080, cached).allowed is False
    assert calls == [("local.test", 8080), ("local.test", 9090)]


@pytest.mark.parametrize("restricted_ip", ["10.0.0.1", "169.254.169.254", "::ffff:127.0.0.1"])
def test_cached_private_or_restricted_ips_remain_refused_every_hop(restricted_ip: str) -> None:
    calls: list[tuple[str, int]] = []

    def _private_resolver(host: str, port: int) -> tuple[str, ...]:
        calls.append((host, port))
        return (restricted_ip,)

    cached = CachedAddressResolver(_private_resolver)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
    first = validate_destination("https://evil.example/a.pdf", policy, cached)
    second = validate_destination("https://evil.example/b.pdf", policy, cached)
    assert first.allowed is False
    assert second.allowed is False
    assert len(calls) == 1


def test_cached_resolver_expires_after_ttl_and_rejects_control_chars() -> None:
    calls: list[tuple[str, int]] = []
    now = {"t": 100.0}

    def _resolve(host: str, port: int) -> tuple[str, ...]:
        calls.append((host, port))
        return ("93.184.216.34",)

    policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
    cached = CachedAddressResolver(_resolve, ttl_seconds=10.0, clock=lambda: now["t"])
    assert validate_destination("https://ttl.example/1.pdf", policy, cached).allowed is True
    now["t"] = 105.0
    assert validate_destination("https://ttl.example/2.pdf", policy, cached).allowed is True
    assert len(calls) == 1
    now["t"] = 111.0
    assert validate_destination("https://ttl.example/3.pdf", policy, cached).allowed is True
    assert len(calls) == 2
    assert validate_destination("https://ttl.example/a\nb.pdf", policy, cached).allowed is False


def _dns_cache_target(base_url: str) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/dns-cache"),
        source_kind="academic_paper",
        title="DNS Cache",
        links=(TargetLink(url=f"{base_url}/normal.pdf", channel="open_link"),),
    )


def test_staging_guard_caches_dns_per_guard_and_isolates_across_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, int]] = []
    real_resolve = resolve_host_addresses

    def _counting_resolve(host: str, port: int) -> tuple[str, ...]:
        calls.append((host, port))
        return real_resolve(host, port)

    monkeypatch.setattr("m11_staging_guard.destination.resolve_host_addresses", _counting_resolve)
    server = StagingTestServer()
    server.start()
    try:
        with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
            write_section(ctx, "staging", StagingSettings(delete_retry_seconds=0.1))
            limits = DownloadLimits(max_bytes=1024 * 1024, timeout_seconds=5.0, max_attempts=1)
            policy = DestinationPolicy(
                user_agent="RAG-Forge/1.0", allowed_loopback_ports=(server.port,)
            )
            target = _dns_cache_target(server.base_url)
            with open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as first_guard:
                with first_guard.acquire(target) as out_one:
                    assert out_one.status == "staged"
                with first_guard.acquire(target) as out_two:
                    assert out_two.status == "staged"
            assert len(calls) == 1
            with (
                open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as second_guard,
                second_guard.acquire(target) as out_three,
            ):
                assert out_three.status == "staged"
            assert len(calls) == 2
    finally:
        server.stop()
