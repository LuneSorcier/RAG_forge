import hashlib
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from pydantic import BaseModel, SecretStr

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    ExtendedAccessPort,
    ExtendedFetchResult,
    NoExtendedAccess,
    SessionCookie,
    TargetLink,
)
from m11_staging_guard.guard import open_staging_guard
from m11_staging_guard.selftest.server import (
    EXPECTED_COOKIE_TOKEN,
    EXTENDED_PAYLOAD,
    HUGE_TOTAL_BYTES,
    NORMAL_PAYLOAD,
    StagingTestServer,
)

if TYPE_CHECKING:
    from pathlib import Path

SENTENCE_LEFTOVER: str = "A leftover file from a crash is removed at startup"
SENTENCE_NORMAL: str = "A normal download is stored, then deleted when processing of that file ends"
SENTENCE_BYTE_LIMIT: str = "A 5 MB file is stopped as soon as it passes 1 MB (test setting)"
SENTENCE_STALLED: str = "A stalled server is dropped after 3 seconds (test setting)"
SENTENCE_RETRIES: str = "A failing link is tried 3 times, then given up"
SENTENCE_EXTENDED: str = (
    "When the open links fail, the optional extended route (test version) "
    "supplies a new link, and that file is also deleted"
)

SELF_TEST_MAX_BYTES: int = 1048576
SELF_TEST_TIMEOUT_SECONDS: float = 3.0
SELF_TEST_MAX_ATTEMPTS: int = 3
SELF_TEST_USER_AGENT: str = "RAG-Forge/1.0 (m11-selftest)"


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str
    passed: bool
    expected: str | None = None
    actual: str | None = None


@dataclass(frozen=True)
class SelfTestLab:
    context: RuntimeContext
    server: StagingTestServer
    limits: DownloadLimits
    loopback_policy: DestinationPolicy
    strict_policy: DestinationPolicy


class _TestExtendedRoute(ExtendedAccessPort):
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        return ExtendedFetchResult(
            status="resolved_url",
            resolved_url=f"{self._base_url}/ext-redirect",
            cookies=(
                SessionCookie(
                    name="session_tok",
                    value=SecretStr(EXPECTED_COOKIE_TOKEN),
                    domain="127.0.0.1",
                    path="/",
                ),
            ),
            request_headers=(
                ("User-Agent", SELF_TEST_USER_AGENT),
                ("Referer", f"{self._base_url}/portal"),
            ),
            detail=f"resolved extended route for {target.canonical_id}",
        )


def staging_file_count(context: RuntimeContext) -> int:
    if not context.paths.staging_dir.is_dir():
        return 0
    return sum(1 for item in context.paths.staging_dir.rglob("*") if item.is_file())


def make_target(canonical_id: str, url: str) -> AcquisitionTarget:
    return AcquisitionTarget(
        canonical_id=CanonicalSourceId(canonical_id),
        source_kind="academic_paper",
        title="Self-test source",
        links=(TargetLink(url=url, channel="open_link"),),
    )


def check_leftover_removed(lab: SelfTestLab) -> SelfTestCheck:
    lab.context.paths.staging_dir.mkdir(parents=True, exist_ok=True)
    leftover = lab.context.paths.staging_dir / "leftover-crash.pdf"
    leftover.write_bytes(b"orphaned bytes from crash")
    with open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()):
        gone = not leftover.exists()
        remaining = staging_file_count(lab.context)
    passed = gone and remaining == 0
    return SelfTestCheck(
        sentence=SENTENCE_LEFTOVER,
        passed=passed,
        expected="leftover removed and 0 files in staging",
        actual=f"gone={gone}, remaining={remaining}",
    )


def check_normal_download(lab: SelfTestLab) -> SelfTestCheck:
    target = make_target("doi:10.1000/normal", f"{lab.server.base_url}/normal.pdf")
    expected_sha = hashlib.sha256(NORMAL_PAYLOAD).hexdigest()
    existed_during = False
    sha_ok = False
    staged_path: Path | None = None
    with (
        open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()) as grd,
        grd.acquire(target) as outcome,
    ):
        if outcome.status == "staged" and outcome.artifact is not None:
            staged_path = outcome.artifact.path
            existed_during = staged_path.is_file()
            sha_ok = (
                outcome.artifact.sha256_hex == expected_sha
                and outcome.artifact.byte_size == len(NORMAL_PAYLOAD)
            )
    deleted_after = staged_path is not None and not staged_path.exists()
    remaining = staging_file_count(lab.context)
    passed = existed_during and sha_ok and deleted_after and remaining == 0
    actual_detail = (
        f"during={existed_during}, sha_ok={sha_ok}, deleted={deleted_after}, rem={remaining}"
    )
    return SelfTestCheck(
        sentence=SENTENCE_NORMAL,
        passed=passed,
        expected="stored with matching sha256, then deleted",
        actual=actual_detail,
    )


def check_byte_limit(lab: SelfTestLab) -> SelfTestCheck:
    target = make_target("doi:10.1000/huge", f"{lab.server.base_url}/huge.bin")
    with (
        open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()) as grd,
        grd.acquire(target) as outcome,
    ):
        status = outcome.status
        artifact = outcome.artifact
    sent = lab.server.huge_bytes_sent
    remaining = staging_file_count(lab.context)
    passed = (
        status == "exceeded_byte_limit"
        and artifact is None
        and sent < HUGE_TOTAL_BYTES
        and remaining == 0
    )
    return SelfTestCheck(
        sentence=SENTENCE_BYTE_LIMIT,
        passed=passed,
        expected=f"exceeded_byte_limit with sent<{HUGE_TOTAL_BYTES} and remaining=0",
        actual=f"status={status}, sent={sent}, remaining={remaining}",
    )


def check_stalled_server(lab: SelfTestLab) -> SelfTestCheck:
    target = make_target("doi:10.1000/stalled", f"{lab.server.base_url}/stalled.pdf")
    started = time.monotonic()
    with (
        open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()) as grd,
        grd.acquire(target) as outcome,
    ):
        status = outcome.status
    elapsed = time.monotonic() - started
    remaining = staging_file_count(lab.context)
    passed = status == "timed_out" and 2.5 <= elapsed <= 6.0 and remaining == 0
    return SelfTestCheck(
        sentence=SENTENCE_STALLED,
        passed=passed,
        expected="timed_out near 3 seconds and remaining=0",
        actual=f"status={status}, elapsed={elapsed:.2f}s, remaining={remaining}",
    )


def check_failing_retries(lab: SelfTestLab) -> SelfTestCheck:
    before = len(lab.server.hits("/always-fail.pdf"))
    target = make_target("doi:10.1000/fail", f"{lab.server.base_url}/always-fail.pdf")
    with (
        open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()) as grd,
        grd.acquire(target) as outcome,
    ):
        status = outcome.status
    attempts = len(lab.server.hits("/always-fail.pdf")) - before
    remaining = staging_file_count(lab.context)
    passed = status == "failed" and attempts == SELF_TEST_MAX_ATTEMPTS and remaining == 0
    return SelfTestCheck(
        sentence=SENTENCE_RETRIES,
        passed=passed,
        expected=f"failed after {SELF_TEST_MAX_ATTEMPTS} attempts",
        actual=f"status={status}, attempts={attempts}, remaining={remaining}",
    )


def check_extended_route(lab: SelfTestLab) -> SelfTestCheck:
    target = make_target("doi:10.1000/ext", f"{lab.server.base_url}/always-fail.pdf")
    expected_sha = hashlib.sha256(EXTENDED_PAYLOAD).hexdigest()
    extended = _TestExtendedRoute(lab.server.base_url)
    staged_path: Path | None = None
    staged_ok = False
    with (
        open_staging_guard(lab.context, lab.limits, lab.loopback_policy, extended) as grd,
        grd.acquire(target) as outcome,
    ):
        if outcome.status == "staged" and outcome.artifact is not None:
            staged_path = outcome.artifact.path
            staged_ok = (
                outcome.artifact.acquisition_channel == "extended_access"
                and outcome.artifact.sha256_hex == expected_sha
                and staged_path.is_file()
            )
    deleted_after = staged_path is not None and not staged_path.exists()
    remaining = staging_file_count(lab.context)
    passed = staged_ok and deleted_after and remaining == 0
    return SelfTestCheck(
        sentence=SENTENCE_EXTENDED,
        passed=passed,
        expected="staged via extended_access and deleted after exit",
        actual=f"staged_ok={staged_ok}, deleted={deleted_after}, remaining={remaining}",
    )
