import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, Protocol, override
from urllib.parse import urlsplit

from ddgs import DDGS
from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException

from m02_runtime.api import CancelToken
from m02_runtime.contracts import Clock, LanguageCode
from m06_harvest_core.contracts import (
    PoliteHttpClient,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m09_community_web.contracts import BackendQuotaExhausted, WebResult, WebSearchBackend
from m09_community_web.parsing import ALLOWED_HTTP_PREFIXES, clean_plain_text
from m09_community_web.regions import ddgs_region_for

DEFAULT_DDGS_TIMEOUT_SECONDS: int = 10
BLOCKED_NON_DOCUMENT_HOSTS: frozenset[str] = frozenset(
    {
        "youtube.com",
        "youtu.be",
        "vimeo.com",
        "tiktok.com",
        "instagram.com",
        "facebook.com",
        "x.com",
        "twitter.com",
    }
)
MAX_TITLE_ELLIPSIS_COUNT: int = 2
MAX_SERP_TITLE_LENGTH: int = 220
MIN_GLUED_SEGMENT_DELIMITERS: int = 2
SERP_SEGMENT_PATTERN: re.Pattern[str] = re.compile(
    r"(?:\s+[|\-\u2013\u2014\u00b7\u2022\u00bb\u203a]\s+|\.{3}|\u2026|https?://|www\.)",
    re.IGNORECASE,
)
MIN_GLUED_SITE_MARKERS: int = 2
MIN_REPEATED_BRACKET_TAGS: int = 2
SITE_MARKER_PATTERN: re.Pattern[str] = re.compile(
    r"(?:google\s+patents|google\s+scholar|wikipedia|위키백과|ウィキペディア|维基百科|百度百科)",
    re.IGNORECASE,
)
GLUED_SITE_MARKER_PATTERN: re.Pattern[str] = re.compile(
    r"(?:google\s+patents|google\s+scholar|wikipedia|위키백과|우리\s+모두의\s+백과사전|"
    r"ウィキペディア|维基百科|百度百科)"
    r"[^\s,.;:!?)\]|/\-\u2013\u2014\u00b7\u2022\u00bb\u203a'\"\u201d\u2019]",
    re.IGNORECASE,
)
BRACKET_TAG_PATTERN: re.Pattern[str] = re.compile(r"(?:\[[^\[\]]{2,24}\]|【[^【】]{2,24}】)")


class DdgsClient(Protocol):
    def text(self, query: str, region: str, max_results: int) -> tuple[Mapping[str, str], ...]: ...


def ddgs_fixture_key(query: str, region: str, max_results: int) -> str:
    canonical = json.dumps(
        {"max_results": max_results, "query": query},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    text = f"DDGS\n{region}\n{canonical}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _coerce_ddgs_row(raw_row: object) -> dict[str, str] | None:
    if not isinstance(raw_row, Mapping):
        return None
    cleaned: dict[str, str] = {}
    for field in ("href", "title", "body"):
        value = raw_row.get(field)
        if isinstance(value, str):
            cleaned[field] = value
    return cleaned if cleaned else None


class LiveDdgsClient(DdgsClient):
    def __init__(self, timeout_seconds: float = DEFAULT_DDGS_TIMEOUT_SECONDS) -> None:
        self._timeout = max(1, round(timeout_seconds))

    @override
    def text(self, query: str, region: str, max_results: int) -> tuple[Mapping[str, str], ...]:
        raw_rows = DDGS(timeout=self._timeout).text(query, region=region, max_results=max_results)
        rows = [_coerce_ddgs_row(item) for item in raw_rows]
        return tuple(row for row in rows if row is not None)


class FixtureDdgsClient(DdgsClient):
    def __init__(
        self,
        directory: Path,
        mode: Literal["replay", "record"] = "replay",
        live_client: DdgsClient | None = None,
    ) -> None:
        self._directory = directory
        self._mode = mode
        self._live = live_client

    @override
    def text(self, query: str, region: str, max_results: int) -> tuple[Mapping[str, str], ...]:
        path = self._directory / f"{ddgs_fixture_key(query, region, max_results)}.json"
        if self._mode == "record":
            delegate = self._live if self._live is not None else LiveDdgsClient()
            recorded = delegate.text(query, region, max_results)
            self._write_fixture(path, recorded)
            return recorded
        return self._read_fixture(path, query)

    def _write_fixture(self, path: Path, rows: tuple[Mapping[str, str], ...]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"results": [dict(row) for row in rows]}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _read_fixture(self, path: Path, query: str) -> tuple[Mapping[str, str], ...]:
        if not path.is_file():
            message = f"No recorded ddgs fixture {path.name} for query '{query}'"
            raise ProviderResponseInvalid(message)
        try:
            decoded: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            message = f"Damaged ddgs fixture {path.name}"
            raise ProviderResponseInvalid(message) from error
        if not isinstance(decoded, dict) or not isinstance(decoded.get("results"), list):
            message = f"Damaged ddgs fixture {path.name}: missing results list"
            raise ProviderResponseInvalid(message)
        rows = [_coerce_ddgs_row(entry) for entry in decoded["results"]]
        return tuple(row for row in rows if row is not None)


def _is_blocked_host(url: str) -> bool:
    hostname = (urlsplit(url).hostname or "").lower().rstrip(".")
    if not hostname:
        return True
    return any(
        hostname == blocked or hostname.endswith(f".{blocked}")
        for blocked in BLOCKED_NON_DOCUMENT_HOSTS
    )


def _has_glued_serp_markers(normalized: str) -> bool:
    if GLUED_SITE_MARKER_PATTERN.search(normalized) is not None:
        return True
    if len(SITE_MARKER_PATTERN.findall(normalized)) >= MIN_GLUED_SITE_MARKERS:
        return True
    tags = [
        tag.casefold()
        for tag in BRACKET_TAG_PATTERN.findall(normalized)
        if tag.casefold() != "[sic]"
    ]
    return any(count >= MIN_REPEATED_BRACKET_TAGS for count in Counter(tags).values())


def _is_malformed_serp_title(title: str) -> bool:
    normalized = title.replace("\u2026", "...")
    if normalized.count("...") >= MAX_TITLE_ELLIPSIS_COUNT:
        return True
    if _has_glued_serp_markers(normalized):
        return True
    if len(normalized) <= MAX_SERP_TITLE_LENGTH:
        return False
    return len(SERP_SEGMENT_PATTERN.findall(normalized)) >= MIN_GLUED_SEGMENT_DELIMITERS


def _row_to_web_result(row: Mapping[str, str]) -> WebResult | None:
    url = row.get("href", "").strip()
    if not url or not url.startswith(ALLOWED_HTTP_PREFIXES) or _is_blocked_host(url):
        return None
    raw_title = clean_plain_text(row.get("title"))
    if _is_malformed_serp_title(raw_title):
        return None
    title = raw_title or url
    snippet = clean_plain_text(row.get("body"))
    return WebResult(url=url, title=title, snippet=snippet)


class DdgsBackend(WebSearchBackend):
    def __init__(
        self,
        clock: Clock,
        min_interval_seconds: float,
        *,
        cancel: CancelToken | None = None,
        client: DdgsClient | None = None,
    ) -> None:
        self._clock = clock
        self._min_interval_seconds = max(0.0, min_interval_seconds)
        self._cancel = cancel
        self._client: DdgsClient = client if client is not None else LiveDdgsClient()
        self._last_call_monotonic: float | None = None

    @property
    @override
    def name(self) -> str:
        return "ddgs"

    @property
    @override
    def supports_operators(self) -> bool:
        return True

    @override
    def search(
        self,
        query: str,
        language: LanguageCode,
        max_results: int,
        http: PoliteHttpClient,
    ) -> tuple[WebResult, ...]:
        _ = http
        self._wait_for_spacing()
        region = ddgs_region_for(language)
        try:
            rows = self._client.text(query, region=region, max_results=max_results)
        except RatelimitException:
            raise BackendQuotaExhausted(self.name) from None
        except TimeoutException:
            message = f"ddgs timed out for query '{query}'"
            raise ProviderTimeout(message) from None
        except DDGSException as error:
            message = f"ddgs failed for query '{query}': {error}"
            raise ProviderResponseInvalid(message) from None
        results: list[WebResult] = []
        for row in rows:
            item = _row_to_web_result(row)
            if item is not None:
                results.append(item)
                if len(results) >= max_results:
                    break
        return tuple(results)

    def _wait_for_spacing(self) -> None:
        if self._cancel is not None:
            self._cancel.raise_if_cancelled()
        if self._last_call_monotonic is not None and self._min_interval_seconds > 0:
            elapsed = self._clock.monotonic() - self._last_call_monotonic
            remaining = self._min_interval_seconds - elapsed
            if remaining > 0:
                self._clock.sleep(remaining)
        if self._cancel is not None:
            self._cancel.raise_if_cancelled()
        self._last_call_monotonic = self._clock.monotonic()
