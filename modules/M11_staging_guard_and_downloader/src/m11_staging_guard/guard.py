from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import TYPE_CHECKING, Self, override

from filelock import FileLock, Timeout

from m02_runtime.api import RuntimeContext
from m11_staging_guard.cleanup import delete_file_with_retry, sweep_staging_dir
from m11_staging_guard.contracts import (
    MODULE_ID,
    AcquisitionTarget,
    BuildFolderBusy,
    DestinationPolicy,
    DownloadLimits,
    ExtendedAccessPort,
    ExtendedFetchResult,
    LocalFileSpec,
    StagedArtifact,
    StagingGuard,
    StagingOutcome,
    StagingSettings,
    TargetLink,
)
from m11_staging_guard.destination import CachedAddressResolver
from m11_staging_guard.downloader import download_with_retries
from m11_staging_guard.local_stage import stage_local_file
from m11_staging_guard.stream import DownloadAttemptResult, DownloadContext, DownloadRequest
from m11_staging_guard.wayback import try_wayback_rescue

if TYPE_CHECKING:
    from pathlib import Path

BUILD_LOCK_FILENAME: str = "build.lock"


class ActiveLeaseError(RuntimeError):
    @classmethod
    def already_active(cls) -> Self:
        return cls("Only one staged artifact lease may be active at a time")


def _select_open_failure(failures: tuple[DownloadAttemptResult, ...]) -> DownloadAttemptResult:
    for preferred in ("exceeded_byte_limit", "timed_out"):
        for item in failures:
            if item.status == preferred:
                return item
    return failures[-1]


def _artifact_from_attempt(
    target: AcquisitionTarget,
    request: DownloadRequest,
    attempt: DownloadAttemptResult,
    total_attempts: int,
) -> StagedArtifact:
    if attempt.path is None or attempt.resolved_url is None:
        raise ActiveLeaseError.already_active()
    return StagedArtifact(
        canonical_id=target.canonical_id,
        acquisition_channel=request.channel,
        resolved_url=attempt.resolved_url,
        requested_url=request.url,
        path=attempt.path,
        byte_size=attempt.byte_size,
        sha256_hex=attempt.sha256_hex,
        content_type_header=attempt.content_type_header,
        attempts_used=total_attempts,
    )


def _redact_extended_cookies(result: ExtendedFetchResult, runtime: RuntimeContext) -> None:
    for cookie in result.cookies:
        secret_value = cookie.value.get_secret_value()
        if secret_value:
            runtime.logger.redact_value(secret_value)


class ManagedStagingGuard(StagingGuard):
    def __init__(
        self,
        download_ctx: DownloadContext,
        extended: ExtendedAccessPort,
    ) -> None:
        self._download_ctx = download_ctx
        self._extended = extended
        self._active_lease = False
        self._staged_path: Path | None = None

    @override
    @contextmanager
    def acquire(self, target: AcquisitionTarget) -> Iterator[StagingOutcome]:
        if self._active_lease:
            raise ActiveLeaseError.already_active()
        self._active_lease = True
        try:
            yield self._stage_target(target)
        finally:
            staged_path = self._staged_path
            self._staged_path = None
            self._active_lease = False
            if staged_path is not None:
                delete_file_with_retry(
                    staged_path,
                    self._download_ctx.delete_retry_seconds,
                    self._download_ctx.runtime,
                )
                self._download_ctx.runtime.logger.event(
                    MODULE_ID,
                    "INFO",
                    "staged_artifact_deleted",
                    {"canonical_id": str(target.canonical_id)},
                )

    def _stage_artifact(
        self,
        target: AcquisitionTarget,
        request: DownloadRequest,
        attempt: DownloadAttemptResult,
        total_attempts: int,
    ) -> StagingOutcome:
        self._staged_path = attempt.path
        artifact = _artifact_from_attempt(target, request, attempt, total_attempts)
        self._download_ctx.runtime.logger.event(
            MODULE_ID,
            "INFO",
            "artifact_staged",
            {
                "canonical_id": str(target.canonical_id),
                "channel": request.channel,
                "byte_size": artifact.byte_size,
                "attempts_used": artifact.attempts_used,
            },
        )
        return StagingOutcome(status="staged", artifact=artifact)

    def _stage_target(self, target: AcquisitionTarget) -> StagingOutcome:
        self._download_ctx.runtime.cancel.raise_if_cancelled()
        total_attempts = 0
        failed_pairs: list[tuple[TargetLink, DownloadAttemptResult]] = []
        for link in target.links:
            request = DownloadRequest(url=link.url, channel=link.channel)
            attempt = download_with_retries(request, self._download_ctx)
            total_attempts += attempt.attempts_used
            if attempt.status == "staged":
                return self._stage_artifact(target, request, attempt, total_attempts)
            failed_pairs.append((link, attempt))
        if self._download_ctx.wayback_rescue_enabled:
            rescued = try_wayback_rescue(tuple(failed_pairs), self._download_ctx)
            if rescued is not None:
                req, att, extra = rescued
                return self._stage_artifact(target, req, att, total_attempts + extra)
        open_failures = tuple(item[1] for item in failed_pairs)
        if not target.allow_extended:
            return self._open_failure_outcome(
                target, open_failures, "No open download link succeeded"
            )
        return self._try_extended(target, total_attempts, open_failures)

    def _open_failure_outcome(
        self,
        target: AcquisitionTarget,
        open_failures: tuple[DownloadAttemptResult, ...],
        fallback_detail: str,
    ) -> StagingOutcome:
        if not open_failures:
            return StagingOutcome(status="unavailable", failure_reason=fallback_detail)
        return self._failed_outcome(target, _select_open_failure(open_failures))

    def _try_extended(
        self,
        target: AcquisitionTarget,
        prior_attempts: int,
        open_failures: tuple[DownloadAttemptResult, ...],
    ) -> StagingOutcome:
        runtime = self._download_ctx.runtime
        ext_result = self._extended.find(target)
        _redact_extended_cookies(ext_result, runtime)
        runtime.logger.event(
            MODULE_ID,
            "INFO",
            "extended_access_checked",
            {"canonical_id": str(target.canonical_id), "status": ext_result.status},
        )
        if ext_result.status == "local_file" and ext_result.local_file is not None:
            return self._stage_local_file(target, ext_result.local_file, prior_attempts)
        if ext_result.status == "resolved_url" and ext_result.resolved_url:
            return self._download_extended(target, ext_result, prior_attempts)
        if ext_result.status == "handoff_deferred":
            return StagingOutcome(status="deferred_human", failure_reason=ext_result.detail)
        return self._open_failure_outcome(target, open_failures, ext_result.detail)

    def _failed_outcome(
        self,
        target: AcquisitionTarget,
        attempt: DownloadAttemptResult,
    ) -> StagingOutcome:
        payload = {
            "canonical_id": str(target.canonical_id),
            "status": attempt.status,
            "reason": attempt.failure_reason,
        }
        self._download_ctx.runtime.logger.event(
            MODULE_ID, "WARNING", "artifact_staging_failed", payload
        )
        return StagingOutcome(status=attempt.status, failure_reason=attempt.failure_reason)

    def _stage_local_file(
        self,
        target: AcquisitionTarget,
        local_file: LocalFileSpec,
        prior_attempts: int,
    ) -> StagingOutcome:
        attempt = stage_local_file(local_file, self._download_ctx)
        if attempt.status == "staged":
            request = DownloadRequest(url=local_file.source_uri, channel="extended_access")
            return self._stage_artifact(target, request, attempt, prior_attempts + 1)
        return self._failed_outcome(target, attempt)

    def _download_extended(
        self,
        target: AcquisitionTarget,
        ext_result: ExtendedFetchResult,
        prior_attempts: int,
    ) -> StagingOutcome:
        resolved_url = ext_result.resolved_url or ""
        request = DownloadRequest(
            url=resolved_url,
            channel="extended_access",
            cookies=ext_result.cookies,
            request_headers=ext_result.request_headers,
        )
        attempt = download_with_retries(request, self._download_ctx)
        if attempt.status == "staged":
            return self._stage_artifact(
                target, request, attempt, prior_attempts + attempt.attempts_used
            )
        return self._failed_outcome(target, attempt)


def limits_from_settings(context: RuntimeContext) -> DownloadLimits:
    settings = context.section("staging", StagingSettings)
    return DownloadLimits(
        max_bytes=settings.max_bytes,
        timeout_seconds=settings.timeout_seconds,
        max_attempts=settings.max_attempts,
    )


@contextmanager
def open_staging_guard(
    context: RuntimeContext,
    limits: DownloadLimits,
    policy: DestinationPolicy,
    extended: ExtendedAccessPort,
) -> Iterator[StagingGuard]:
    settings = context.section("staging", StagingSettings)
    context.paths.locks_dir.mkdir(parents=True, exist_ok=True)
    lock_path = context.paths.locks_dir / BUILD_LOCK_FILENAME
    build_lock = FileLock(lock_path, timeout=0)
    try:
        build_lock.acquire(timeout=0)
    except Timeout:
        context.logger.event(MODULE_ID, "WARNING", "build_lock_busy", {"lock_path": str(lock_path)})
        raise BuildFolderBusy from None
    try:
        sweep_staging_dir(context.paths.staging_dir, settings.delete_retry_seconds, context)
        context.logger.event(MODULE_ID, "INFO", "staging_guard_opened", {})
        download_ctx = DownloadContext(
            runtime=context,
            limits=limits,
            policy=policy,
            delete_retry_seconds=settings.delete_retry_seconds,
            resolver=CachedAddressResolver(),
            wayback_rescue_enabled=settings.wayback_rescue_enabled,
        )
        yield ManagedStagingGuard(download_ctx=download_ctx, extended=extended)
    finally:
        build_lock.release()
        context.logger.event(MODULE_ID, "INFO", "staging_guard_closed", {})


def open_guard_context(
    context: RuntimeContext,
    limits: DownloadLimits,
    policy: DestinationPolicy,
    extended: ExtendedAccessPort,
) -> AbstractContextManager[StagingGuard]:
    return open_staging_guard(context, limits, policy, extended)
