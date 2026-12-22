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
from m08_books_archives.parsing import collect_round_robin, normalize_search_term

type LanguageTerms = tuple[LanguageCode, tuple[str, ...]]
type TermSearch = Callable[[str, LanguageCode], tuple[DiscoveredCandidate, ...]]


@dataclass(frozen=True)
class TermIsolation:
    module_id: str
    provider_name: str
    logger: RunLogger

    def harvest(
        self, language_terms: Iterable[LanguageTerms], limit: int, search_term: TermSearch
    ) -> tuple[DiscoveredCandidate, ...]:
        results: list[DiscoveredCandidate] = []
        any_term_succeeded = False
        last_error: Exception | None = None
        for language, terms in language_terms:
            buckets: list[tuple[DiscoveredCandidate, ...]] = []
            for term in terms:
                try:
                    buckets.append(search_term(term, language))
                    any_term_succeeded = True
                except (
                    ProviderHttpError,
                    ProviderResponseInvalid,
                    ProviderTimeout,
                    ProviderRateLimited,
                ) as error:
                    last_error = error
                    self._log_failure(language, error)
            results.extend(collect_round_robin(buckets, limit))
        if last_error is not None and not any_term_succeeded:
            raise last_error
        return tuple(results)

    def _log_failure(self, language: LanguageCode, error: Exception) -> None:
        self.logger.event(
            self.module_id,
            "WARNING",
            "provider_term_failed",
            {
                "provider": self.provider_name,
                "language": language,
                "error_class": type(error).__name__,
            },
        )


def book_language_terms(query: HarvestQuery) -> tuple[LanguageTerms, ...]:
    return tuple(
        (group.language, tuple(term for term in group.book_queries if normalize_search_term(term)))
        for group in query.language_queries
    )
