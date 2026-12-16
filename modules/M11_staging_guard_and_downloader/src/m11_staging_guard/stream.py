import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx

from m02_runtime.api import RuntimeContext
from m11_staging_guard.cleanup import allocate_staged_path, delete_file_with_retry
from m11_staging_guard.contracts import (
    AcquisitionChannel,
    DestinationPolicy,
    DownloadLimits,
    SessionCookie,
)
from m11_staging_guard.destination import AddressResolver, resolve_host_addresses

type AttemptStatus = Literal["staged", "exceeded_byte_limit", "timed_out", "failed"]
DEFAULT_ACCEPT_HEADER: str = (
    "application/pdf,text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
)
DEFAULT_ACCEPT_LANGUAGE_HEADER: str = "en-US,en;q=0.9"
DEFAULT_CACHE_CONTROL_HEADER: str = "no-cache"


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    channel: AcquisitionChannel
    cookies: tuple[SessionCookie, ...] = ()
    request_headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class DownloadContext:
    runtime: RuntimeContext
    limits: DownloadLimits
    policy: DestinationPolicy
    delete_retry_seconds: float
    max_retry_after_seconds: float = 30.0
    resolver: AddressResolver | None = None
    wayback_rescue_enabled: bool = False
    wayback_api_url: str = "https://archive.org/wayback/available"

    @property
    def effective_resolver(self) -> AddressResolver:
        return resolve_host_addresses if self.resolver is None else self.resolver


@dataclass(frozen=True)
class DownloadAttemptResult:
    status: AttemptStatus
    resolved_url: str | None = None
    path: Path | None = None
    byte_size: int = 0
    sha256_hex: str = ""
    content_type_header: str | None = None
    failure_reason: str | None = None
    retryable: bool = False
    attempts_used: int = 1
    retry_after_seconds: float | None = None
    close_connection_on_retry: bool = False


def build_request_headers(
    policy: DestinationPolicy,
    extra_headers: tuple[tuple[str, str], ...],
) -> dict[str, str]:
    headers: dict[str, str] = {
        "User-Agent": policy.user_agent,
        "Accept": DEFAULT_ACCEPT_HEADER,
        "Accept-Language": DEFAULT_ACCEPT_LANGUAGE_HEADER,
        "Cache-Control": DEFAULT_CACHE_CONTROL_HEADER,
    }
    for name, value in extra_headers:
        lowered = name.strip().lower()
        if lowered == "user-agent":
            headers["User-Agent"] = value
        elif lowered == "referer":
            headers["Referer"] = value
    return headers


def build_cookie_jar(
    cookies: tuple[SessionCookie, ...],
    runtime: RuntimeContext,
) -> httpx.Cookies:
    jar = httpx.Cookies()
    for cookie in cookies:
        secret_value = cookie.value.get_secret_value()
        if secret_value:
            runtime.logger.redact_value(secret_value)
        jar.set(
            name=cookie.name,
            value=secret_value,
            domain=cookie.domain,
            path=cookie.path,
        )
    return jar


def declared_content_length(response: httpx.Response) -> int | None:
    raw_value = response.headers.get("content-length")
    if raw_value is None:
        return None
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _clean_content_type(raw_value: str | None) -> str | None:
    if raw_value is None:
        return None
    cleaned = raw_value.strip()
    return cleaned if cleaned else None


def _stream_body(
    response: httpx.Response,
    staged_path: Path,
    download_ctx: DownloadContext,
    link_deadline: float,
) -> tuple[AttemptStatus, int, str, str | None]:
    hasher = hashlib.sha256()
    byte_size = 0
    max_bytes = download_ctx.limits.max_bytes
    with staged_path.open("wb") as handle:
        for chunk in response.iter_bytes():
            download_ctx.runtime.cancel.raise_if_cancelled()
            if download_ctx.runtime.clock.monotonic() > link_deadline:
                reason = f"Download timed out after {download_ctx.limits.timeout_seconds:g}s"
                return ("timed_out", byte_size, "", reason)
            byte_size += len(chunk)
            if byte_size > max_bytes:
                reason = f"Download exceeded limit of {max_bytes} bytes"
                return ("exceeded_byte_limit", byte_size, "", reason)
            handle.write(chunk)
            hasher.update(chunk)
    return ("staged", byte_size, hasher.hexdigest(), None)


def stream_response_to_file(
    response: httpx.Response,
    resolved_url: str,
    download_ctx: DownloadContext,
    link_deadline: float,
) -> DownloadAttemptResult:
    staged_path = allocate_staged_path(download_ctx.runtime.paths.staging_dir, resolved_url)
    keep_file = False
    try:
        status, byte_size, sha256_hex, reason = _stream_body(
            response, staged_path, download_ctx, link_deadline
        )
        if status != "staged":
            return DownloadAttemptResult(status=status, failure_reason=reason, retryable=False)
        keep_file = True
        return DownloadAttemptResult(
            status="staged",
            resolved_url=resolved_url,
            path=staged_path,
            byte_size=byte_size,
            sha256_hex=sha256_hex,
            content_type_header=_clean_content_type(response.headers.get("content-type")),
            retryable=False,
        )
    finally:
        if not keep_file:
            delete_file_with_retry(
                staged_path,
                download_ctx.delete_retry_seconds,
                download_ctx.runtime,
            )
