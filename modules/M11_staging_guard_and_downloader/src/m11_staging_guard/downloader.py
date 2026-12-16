import dataclasses
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from m02_runtime.api import RuntimeContext, build_tls_ssl_context
from m11_staging_guard.contracts import MODULE_ID
from m11_staging_guard.destination import validate_destination
from m11_staging_guard.stream import (
    DownloadAttemptResult,
    DownloadContext,
    DownloadRequest,
    build_cookie_jar,
    build_request_headers,
    declared_content_length,
    stream_response_to_file,
)

MAX_REDIRECTS: int = 10
MIN_CLOSE_RETRY_ATTEMPT: int = 2
RETRY_BACKOFF_SECONDS: float = 0.05
HTTP_OK_MIN: int = 200
HTTP_OK_MAX: int = 300
HTTP_SERVER_ERROR_MIN: int = 500
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({408, 429})
RETRY_AFTER_STATUS_CODES: frozenset[int] = frozenset({429, 503})
REDIRECT_STATUS_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})
URL_PATTERN: re.Pattern[str] = re.compile(r"https?://[^\s'\"]+")
EMAIL_PATTERN: re.Pattern[str] = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~%-]+(?:@|%40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    re.IGNORECASE,
)
SENSITIVE_HEADERS: frozenset[str] = frozenset(
    {"authorization", "cookie", "proxy-authorization", "x-api-key"}
)


@dataclass(frozen=True)
class _RedirectStep:
    next_url: str


def _resolve_redirect_step(
    response: httpx.Response,
    current_url: str,
) -> DownloadAttemptResult | _RedirectStep:
    location = response.headers.get("location")
    if not location:
        return DownloadAttemptResult(
            status="failed",
            failure_reason="Redirect response missing Location header",
            retryable=False,
        )
    return _RedirectStep(next_url=urljoin(current_url, location))


def _parse_retry_after_seconds(response: httpx.Response) -> float | None:
    raw_value = (
        response.headers.get("retry-after")
        if response.status_code in RETRY_AFTER_STATUS_CODES
        else None
    )
    if raw_value is None:
        return None
    try:
        seconds = float(raw_value.strip())
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0.0 else None


def _headers_for_attempt(
    headers: dict[str, str],
    attempt: int,
    *,
    force_close: bool,
) -> dict[str, str]:
    if attempt >= MIN_CLOSE_RETRY_ATTEMPT and force_close:
        return {**headers, "Connection": "close"}
    return headers


def _retry_sleep_seconds(
    result: DownloadAttemptResult,
    attempt: int,
    remaining: float,
    max_retry_after_seconds: float,
) -> float:
    if result.retry_after_seconds is not None:
        return min(result.retry_after_seconds, remaining, max(max_retry_after_seconds, 0.0))
    return min(RETRY_BACKOFF_SECONDS * attempt, remaining)


def _evaluate_response(
    response: httpx.Response,
    current_url: str,
    download_ctx: DownloadContext,
    link_deadline: float,
) -> DownloadAttemptResult | _RedirectStep:
    if response.status_code in REDIRECT_STATUS_CODES:
        return _resolve_redirect_step(response, current_url)
    if response.status_code < HTTP_OK_MIN or response.status_code >= HTTP_OK_MAX:
        retryable = (
            response.status_code in RETRYABLE_STATUS_CODES
            or response.status_code >= HTTP_SERVER_ERROR_MIN
        )
        return DownloadAttemptResult(
            status="failed",
            failure_reason=f"HTTP {response.status_code}",
            retryable=retryable,
            retry_after_seconds=_parse_retry_after_seconds(response),
        )
    declared_len = declared_content_length(response)
    if declared_len is not None and declared_len > download_ctx.limits.max_bytes:
        reason = f"Download exceeded limit of {download_ctx.limits.max_bytes} bytes"
        return DownloadAttemptResult(
            status="exceeded_byte_limit",
            failure_reason=reason,
            retryable=False,
        )
    return stream_response_to_file(response, current_url, download_ctx, link_deadline)


def _strip_url(match: re.Match[str]) -> str:
    raw_url = match.group(0)
    try:
        parts = urlsplit(raw_url)
    except ValueError:
        return raw_url
    clean_netloc = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit(parts._replace(netloc=clean_netloc, query="", fragment=""))


def _safe_error_detail(
    error: Exception,
    runtime: RuntimeContext,
    headers: Mapping[str, str],
) -> str:
    cleaned = URL_PATTERN.sub(_strip_url, str(error))
    for key, val in headers.items():
        if key.lower() in SENSITIVE_HEADERS and val:
            cleaned = cleaned.replace(val, "***")
    cleaned = EMAIL_PATTERN.sub("***", cleaned)
    return runtime.logger.redact_text(cleaned)


def _transport_failure(
    error: Exception,
    current_url: str,
    headers: Mapping[str, str],
    download_ctx: DownloadContext,
) -> DownloadAttemptResult:
    detail = _safe_error_detail(error, download_ctx.runtime, headers)
    reason = f"HTTP transport error during download ({type(error).__name__}: {detail})"
    download_ctx.runtime.logger.event(
        MODULE_ID,
        "WARNING",
        "download_transport_failed",
        {"host": (urlsplit(current_url).hostname or "").lower(), "reason": reason},
    )
    close_on_retry = isinstance(error, (httpx.ProtocolError, httpx.NetworkError, OSError))
    return DownloadAttemptResult(
        status="failed",
        failure_reason=reason,
        retryable=True,
        close_connection_on_retry=close_on_retry,
    )


def _execute_hop(
    client: httpx.Client,
    current_url: str,
    headers: dict[str, str],
    download_ctx: DownloadContext,
    link_deadline: float,
) -> DownloadAttemptResult | _RedirectStep:
    remaining = link_deadline - download_ctx.runtime.clock.monotonic()
    if remaining <= 0.0:
        reason = f"Download timed out after {download_ctx.limits.timeout_seconds:g}s"
        return DownloadAttemptResult(status="timed_out", failure_reason=reason, retryable=False)
    timeout = httpx.Timeout(
        remaining, connect=remaining, read=remaining, write=remaining, pool=remaining
    )
    try:
        with client.stream("GET", current_url, headers=headers, timeout=timeout) as response:
            return _evaluate_response(response, current_url, download_ctx, link_deadline)
    except httpx.TimeoutException:
        exhausted = download_ctx.runtime.clock.monotonic() >= link_deadline
        reason = f"Download timed out after {download_ctx.limits.timeout_seconds:g}s"
        return DownloadAttemptResult(
            status="timed_out",
            failure_reason=reason,
            retryable=not exhausted,
        )
    except (httpx.HTTPError, httpx.InvalidURL, OSError) as error:
        return _transport_failure(error, current_url, headers, download_ctx)


def _update_redirect_headers(
    headers: dict[str, str],
    previous_url: str,
    next_url: str,
) -> dict[str, str]:
    prev_host = (urlsplit(previous_url).hostname or "").lower()
    next_host = (urlsplit(next_url).hostname or "").lower()
    if prev_host != next_host and "Referer" in headers:
        updated = dict(headers)
        updated.pop("Referer", None)
        return updated
    return headers


def _download_once(
    request: DownloadRequest,
    download_ctx: DownloadContext,
    link_deadline: float,
    headers: dict[str, str],
    cookie_jar: httpx.Cookies,
) -> DownloadAttemptResult:
    current_url = request.url
    current_headers = dict(headers)
    with httpx.Client(
        cookies=cookie_jar,
        follow_redirects=False,
        trust_env=False,
        verify=build_tls_ssl_context(),
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            download_ctx.runtime.cancel.raise_if_cancelled()
            check = validate_destination(
                current_url, download_ctx.policy, download_ctx.effective_resolver
            )
            if not check.allowed:
                download_ctx.runtime.logger.event(
                    MODULE_ID,
                    "WARNING",
                    "download_destination_refused",
                    {"channel": request.channel, "reason": check.reason},
                )
                return DownloadAttemptResult(
                    status="failed", failure_reason=check.reason, retryable=False
                )
            hop = _execute_hop(client, current_url, current_headers, download_ctx, link_deadline)
            if not isinstance(hop, _RedirectStep):
                return hop
            current_headers = _update_redirect_headers(current_headers, current_url, hop.next_url)
            current_url = hop.next_url
    return DownloadAttemptResult(
        status="failed",
        failure_reason=f"Exceeded maximum redirects ({MAX_REDIRECTS})",
        retryable=False,
    )


def download_with_retries(
    request: DownloadRequest,
    download_ctx: DownloadContext,
) -> DownloadAttemptResult:
    link_deadline = download_ctx.runtime.clock.monotonic() + download_ctx.limits.timeout_seconds
    headers = build_request_headers(download_ctx.policy, request.request_headers)
    cookie_jar = build_cookie_jar(request.cookies, download_ctx.runtime)
    last_result = DownloadAttemptResult(status="failed", failure_reason="No download attempt made")
    force_close = False
    for attempt in range(1, download_ctx.limits.max_attempts + 1):
        download_ctx.runtime.cancel.raise_if_cancelled()
        attempt_headers = _headers_for_attempt(headers, attempt, force_close=force_close)
        result = _download_once(request, download_ctx, link_deadline, attempt_headers, cookie_jar)
        if result.status == "staged" or not result.retryable:
            return dataclasses.replace(result, attempts_used=attempt)
        force_close = force_close or result.close_connection_on_retry
        last_result = dataclasses.replace(result, attempts_used=attempt)
        if attempt < download_ctx.limits.max_attempts:
            remaining = link_deadline - download_ctx.runtime.clock.monotonic()
            if remaining <= 0.0:
                reason = f"Download timed out after {download_ctx.limits.timeout_seconds:g}s"
                return DownloadAttemptResult(
                    status="timed_out", failure_reason=reason, attempts_used=attempt
                )
            wait = _retry_sleep_seconds(
                result, attempt, remaining, download_ctx.max_retry_after_seconds
            )
            download_ctx.runtime.clock.sleep(wait)
    return last_result
