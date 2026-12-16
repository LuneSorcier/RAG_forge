from collections.abc import Mapping
from typing import override

from m02_runtime.contracts import JsonValue, LanguageCode
from m06_harvest_core.contracts import (
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
)
from m09_community_web.contracts import BackendQuotaExhausted, WebResult, WebSearchBackend
from m09_community_web.parsing import (
    clean_plain_text,
    http_url_value,
    is_blocked_non_document_host,
    list_value,
    mapping_value,
    require_json_list,
    require_json_object,
    string_value,
)

TAVILY_SEARCH_URL: str = "https://api.tavily.com/search"
EXA_SEARCH_URL: str = "https://api.exa.ai/search"
QUOTA_STATUS_CODES: frozenset[int] = frozenset({402, 432, 433})


def _translate_quota_error(backend_name: str, error: ProviderHttpError) -> None:
    if error.status_code in QUOTA_STATUS_CODES:
        raise BackendQuotaExhausted(backend_name) from None
    raise error


def _parse_web_entry(
    raw_entry: JsonValue,
    snippet_keys: tuple[str, ...],
) -> WebResult | None:
    entry = mapping_value(raw_entry)
    if entry is None:
        return None
    url = http_url_value(entry.get("url"))
    if url is None or is_blocked_non_document_host(url):
        return None
    title = clean_plain_text(string_value(entry.get("title"))) or url
    snippet = _extract_snippet(entry, snippet_keys)
    return WebResult(url=url, title=title, snippet=snippet)


def _extract_snippet(entry: dict[str, JsonValue], keys: tuple[str, ...]) -> str:
    for key in keys:
        raw_value = entry.get(key)
        text = string_value(raw_value)
        if text is not None:
            return clean_plain_text(text)
        items = list_value(raw_value)
        for item in items:
            item_text = string_value(item)
            if item_text is not None:
                return clean_plain_text(item_text)
    return ""


def _parse_results_payload(
    payload: JsonValue,
    backend_name: str,
    snippet_keys: tuple[str, ...],
    max_results: int,
) -> tuple[WebResult, ...]:
    root = require_json_object(payload, backend_name)
    entries = require_json_list(root.get("results"), backend_name, "results")
    parsed: list[WebResult] = []
    for raw_entry in entries:
        item = _parse_web_entry(raw_entry, snippet_keys)
        if item is not None:
            parsed.append(item)
            if len(parsed) >= max_results:
                break
    return tuple(parsed)


class TavilyBackend(WebSearchBackend):
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key.strip()

    @property
    @override
    def name(self) -> str:
        return "tavily"

    @property
    @override
    def supports_operators(self) -> bool:
        return False

    @override
    def search(
        self,
        query: str,
        language: LanguageCode,
        max_results: int,
        http: PoliteHttpClient,
    ) -> tuple[WebResult, ...]:
        _ = language
        body: dict[str, JsonValue] = {
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            payload = http.post_json(TAVILY_SEARCH_URL, body, headers=headers)
        except ProviderRateLimited:
            raise BackendQuotaExhausted(self.name) from None
        except ProviderHttpError as error:
            _translate_quota_error(self.name, error)
            raise
        return _parse_results_payload(payload, self.name, ("content", "snippet"), max_results)


class ExaBackend(WebSearchBackend):
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key.strip()

    @property
    @override
    def name(self) -> str:
        return "exa"

    @property
    @override
    def supports_operators(self) -> bool:
        return False

    @override
    def search(
        self,
        query: str,
        language: LanguageCode,
        max_results: int,
        http: PoliteHttpClient,
    ) -> tuple[WebResult, ...]:
        _ = language
        body: dict[str, JsonValue] = {"query": query, "numResults": max_results}
        headers = {"x-api-key": self._api_key}
        try:
            payload = http.post_json(EXA_SEARCH_URL, body, headers=headers)
        except ProviderRateLimited:
            raise BackendQuotaExhausted(self.name) from None
        except ProviderHttpError as error:
            _translate_quota_error(self.name, error)
            raise
        return _parse_results_payload(
            payload, self.name, ("text", "summary", "highlights", "snippet"), max_results
        )


class SearxngBackend(WebSearchBackend):
    def __init__(self, base_url: str) -> None:
        self._search_url = f"{base_url.strip().rstrip('/')}/search"

    @property
    @override
    def name(self) -> str:
        return "searxng"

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
        params = {"q": query, "format": "json", "language": language}
        try:
            payload = http.get_json(self._search_url, params)
        except ProviderRateLimited:
            raise BackendQuotaExhausted(self.name) from None
        except ProviderHttpError as error:
            _translate_quota_error(self.name, error)
            raise
        return _parse_results_payload(payload, self.name, ("content", "snippet"), max_results)


class FakeWebSearchBackend(WebSearchBackend):
    def __init__(
        self,
        name: str = "fake",
        *,
        supports_operators: bool = False,
        responses: Mapping[str, tuple[WebResult, ...] | Exception] | None = None,
        default_results: tuple[WebResult, ...] = (),
    ) -> None:
        self._name = name
        self._supports_operators = supports_operators
        self._responses = dict(responses or {})
        self._default_results = default_results
        self.calls: list[tuple[str, LanguageCode, int]] = []

    @property
    @override
    def name(self) -> str:
        return self._name

    @property
    @override
    def supports_operators(self) -> bool:
        return self._supports_operators

    @override
    def search(
        self,
        query: str,
        language: LanguageCode,
        max_results: int,
        http: PoliteHttpClient,
    ) -> tuple[WebResult, ...]:
        _ = http
        self.calls.append((query, language, max_results))
        outcome = self._responses.get(query, self._default_results)
        if isinstance(outcome, Exception):
            raise outcome
        return tuple(outcome[:max_results])
