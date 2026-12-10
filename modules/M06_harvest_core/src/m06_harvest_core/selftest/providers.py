from collections.abc import Mapping
from dataclasses import dataclass
from typing import override

from m02_runtime.contracts import SUPPORTED_LANGUAGES, JsonValue, LanguageCode, SourceKind
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    LanguageQueries,
    PoliteHttpClient,
    ProviderNotConfigured,
    ProviderResponseInvalid,
)


@dataclass(frozen=True)
class LoopbackProviderSpec:
    name: str
    priority_rank: int
    endpoint: str
    supported_languages: frozenset[LanguageCode] | None = None
    requires_key: bool = False
    api_key: str | None = None


def as_language(raw_value: JsonValue) -> LanguageCode | None:
    return next((code for code in SUPPORTED_LANGUAGES if code == raw_value), None)


def _records(answer: JsonValue, endpoint: str) -> list[Mapping[str, JsonValue]]:
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        message = f"The answer from {endpoint} has no results list"
        raise ProviderResponseInvalid(message)
    return [record for record in results if isinstance(record, dict)]


class LoopbackProvider(HarvestProvider):
    def __init__(self, spec: LoopbackProviderSpec) -> None:
        self._spec = spec

    @property
    @override
    def name(self) -> str:
        return self._spec.name

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return self._spec.priority_rank

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return self._spec.supported_languages

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        if self._spec.requires_key and not self._spec.api_key:
            message = f"{self._spec.name} needs an API key in config/secrets.env"
            raise ProviderNotConfigured(message)
        found: list[DiscoveredCandidate] = []
        for language_queries in query.language_queries:
            limit = query.max_candidates_per_provider_language
            found.extend(self._search_language(language_queries, limit, http))
        return tuple(found)

    def _search_language(
        self, language_queries: LanguageQueries, limit: int, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        terms = language_queries.academic_queries[:1] or ("",)
        params = {"q": terms[0], "lang": language_queries.language}
        secret_params = {"key": self._spec.api_key} if self._spec.api_key else None
        answer = http.get_json(self._spec.endpoint, params, secret_params=secret_params)
        records = _records(answer, self._spec.endpoint)[:limit]
        return tuple(self._candidate(record, language_queries.language) for record in records)

    def _candidate(
        self, record: Mapping[str, JsonValue], query_language: LanguageCode
    ) -> DiscoveredCandidate:
        record_language = record.get("language")
        from_record = record_language is not None
        language = as_language(record_language) if from_record else query_language
        return DiscoveredCandidate(
            provider_name=self._spec.name,
            provider_priority_rank=self._spec.priority_rank,
            source_kind="academic_paper",
            title=str(record.get("title", "")),
            authors=(),
            publication_year=None,
            doi=None,
            isbn=None,
            arxiv_id=None,
            landing_url=str(record.get("url", "")),
            open_download_urls=(),
            abstract_or_snippet=str(record.get("snippet", "")),
            license_label=None,
            language=language,
            language_from_record=from_record,
        )
