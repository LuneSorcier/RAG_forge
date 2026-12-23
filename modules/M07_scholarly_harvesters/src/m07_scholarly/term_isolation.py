from collections.abc import Callable, Iterable
from dataclasses import dataclass

from m02_runtime.api import RunLogger
from m02_runtime.contracts import LanguageCode
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestQuery,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m07_scholarly.parsing import collect_round_robin

type LanguageTerms = tuple[LanguageCode, tuple[str, ...]]
type TermSearch = Callable[[str, LanguageCode], tuple[DiscoveredCandidate, ...]]
type SingleTermSearch = Callable[[str], tuple[DiscoveredCandidate, ...]]


@dataclass(frozen=True)
class SearchGroup:
    label: str
    terms: tuple[str, ...]
    search: SingleTermSearch


def _bind_language(search_term: TermSearch, language: LanguageCode) -> SingleTermSearch:
    def invoke(term: str) -> tuple[DiscoveredCandidate, ...]:
        return search_term(term, language)

    return invoke


@dataclass(frozen=True)
class TermIsolation:
    module_id: str
    provider_name: str
    logger: RunLogger

    def harvest(
        self, language_terms: Iterable[LanguageTerms], limit: int, search_term: TermSearch
    ) -> tuple[DiscoveredCandidate, ...]:
        groups = (
            SearchGroup(label=language, terms=terms, search=_bind_language(search_term, language))
            for language, terms in language_terms
        )
        return self.harvest_groups(groups, limit)

    def harvest_groups(
        self, groups: Iterable[SearchGroup], limit: int
    ) -> tuple[DiscoveredCandidate, ...]:
        results: list[DiscoveredCandidate] = []
        any_term_succeeded = False
        last_error: Exception | None = None
        for group in groups:
            buckets: list[tuple[DiscoveredCandidate, ...]] = []
            for term in group.terms:
                try:
                    buckets.append(group.search(term))
                    any_term_succeeded = True
                except (
                    ProviderHttpError,
                    ProviderResponseInvalid,
                    ProviderTimeout,
                    ProviderRateLimited,
                ) as error:
                    last_error = error
                    self._log_failure(group.label, error)
            results.extend(collect_round_robin(buckets, limit))
        if last_error is not None and not any_term_succeeded:
            raise last_error
        return tuple(results)

    def _log_failure(self, label: str, error: Exception) -> None:
        self.logger.event(
            self.module_id,
            "WARNING",
            "provider_term_failed",
            {
                "provider": self.provider_name,
                "language": label,
                "error_class": type(error).__name__,
            },
        )


def academic_language_terms(query: HarvestQuery) -> tuple[LanguageTerms, ...]:
    return tuple(
        (group.language, tuple(term for term in group.academic_queries if term.strip()))
        for group in query.language_queries
    )
