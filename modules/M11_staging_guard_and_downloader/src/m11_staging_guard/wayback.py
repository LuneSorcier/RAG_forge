from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from m02_runtime.api import build_tls_ssl_context
from m11_staging_guard.contracts import MODULE_ID, TargetLink
from m11_staging_guard.destination import validate_destination
from m11_staging_guard.downloader import download_with_retries
from m11_staging_guard.stream import DownloadAttemptResult, DownloadContext, DownloadRequest

WAYBACK_API_URL: str = "https://archive.org/wayback/available"
WAYBACK_HTTP_OK: int = 200
WAYBACK_SNAPSHOT_STATUS_OK: str = "200"
WAYBACK_LOOKUP_TIMEOUT_SECONDS: float = 10.0
WAYBACK_RESCUE_REASONS: frozenset[str] = frozenset({"HTTP 404", "HTTP 410"})
DNS_FAILURE_PREFIX: str = "Could not resolve host "
SENSITIVE_QUERY_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "apikey",
        "access_token",
        "auth",
        "cookie",
        "email",
        "key",
        "mailto",
        "passwd",
        "password",
        "secret",
        "session",
        "sig",
        "signature",
        "token",
    }
)


def _sanitize_url_for_wayback(original_url: str) -> str | None:
    try:
        parsed = urlsplit(original_url)
    except ValueError:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    query_keys = {key.strip().lower() for key, _ in parse_qsl(parsed.query, keep_blank_values=True)}
    if query_keys & SENSITIVE_QUERY_KEYS:
        return None
    return urlunsplit(parsed._replace(fragment=""))


def is_wayback_rescuable(attempt: DownloadAttemptResult) -> bool:
    if attempt.status != "failed" or attempt.failure_reason is None:
        return False
    return attempt.failure_reason in WAYBACK_RESCUE_REASONS or attempt.failure_reason.startswith(
        DNS_FAILURE_PREFIX
    )


def _extract_snapshot_url(payload: object) -> str | None:
    snapshots = payload.get("archived_snapshots") if isinstance(payload, dict) else None
    closest = snapshots.get("closest") if isinstance(snapshots, dict) else None
    if not isinstance(closest, dict):
        return None
    raw_url = closest.get("url")
    valid = (
        closest.get("available") is True
        and str(closest.get("status", "")) == WAYBACK_SNAPSHOT_STATUS_OK
        and isinstance(raw_url, str)
    )
    cleaned = raw_url.strip() if valid and isinstance(raw_url, str) else ""
    return cleaned if cleaned else None


def _fetch_wayback_payload(original_url: str, download_ctx: DownloadContext) -> object | None:
    query_url = f"{download_ctx.wayback_api_url}?{urlencode({'url': original_url})}"
    timeout_s = min(WAYBACK_LOOKUP_TIMEOUT_SECONDS, download_ctx.limits.timeout_seconds)
    headers = {"User-Agent": download_ctx.policy.user_agent}
    try:
        with httpx.Client(
            follow_redirects=False,
            trust_env=False,
            verify=build_tls_ssl_context(),
            timeout=timeout_s,
        ) as client:
            response = client.get(query_url, headers=headers)
        parsed: object | None = response.json() if response.status_code == WAYBACK_HTTP_OK else None
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError) as exc:
        download_ctx.runtime.logger.event(
            MODULE_ID,
            "WARNING",
            "wayback_lookup_failed",
            {
                "host": (urlsplit(original_url).hostname or "").lower(),
                "error_type": type(exc).__name__,
            },
        )
        return None
    else:
        return parsed


def _validate_snapshot_url(
    snapshot_url: str | None, host: str, download_ctx: DownloadContext
) -> str | None:
    if snapshot_url is None:
        return None
    snap_check = validate_destination(
        snapshot_url, download_ctx.policy, download_ctx.effective_resolver
    )
    if not snap_check.allowed:
        download_ctx.runtime.logger.event(
            MODULE_ID,
            "WARNING",
            "wayback_snapshot_refused",
            {"host": host, "reason": snap_check.reason},
        )
        return None
    download_ctx.runtime.logger.event(MODULE_ID, "INFO", "wayback_snapshot_found", {"host": host})
    return snapshot_url


def lookup_wayback_snapshot(original_url: str, download_ctx: DownloadContext) -> str | None:
    safe_url = _sanitize_url_for_wayback(original_url)
    if safe_url is None:
        return None
    host = (urlsplit(safe_url).hostname or "").lower()
    api_check = validate_destination(
        download_ctx.wayback_api_url, download_ctx.policy, download_ctx.effective_resolver
    )
    if not api_check.allowed:
        download_ctx.runtime.logger.event(
            MODULE_ID, "WARNING", "wayback_lookup_refused", {"reason": api_check.reason}
        )
        return None
    payload = _fetch_wayback_payload(safe_url, download_ctx)
    return _validate_snapshot_url(_extract_snapshot_url(payload), host, download_ctx)


def try_wayback_rescue(
    link_attempts: tuple[tuple[TargetLink, DownloadAttemptResult], ...],
    download_ctx: DownloadContext,
) -> tuple[DownloadRequest, DownloadAttemptResult, int] | None:
    extra_attempts = 0
    for link, attempt in link_attempts:
        download_ctx.runtime.cancel.raise_if_cancelled()
        if not is_wayback_rescuable(attempt):
            continue
        snapshot_url = lookup_wayback_snapshot(link.url, download_ctx)
        if snapshot_url is None:
            continue
        request = DownloadRequest(url=snapshot_url, channel=link.channel)
        rescued = download_with_retries(request, download_ctx)
        extra_attempts += rescued.attempts_used
        if rescued.status == "staged":
            download_ctx.runtime.logger.event(
                MODULE_ID,
                "INFO",
                "wayback_rescue_succeeded",
                {"host": (urlsplit(link.url).hostname or "").lower()},
            )
            return (request, rescued, extra_attempts)
    return None
