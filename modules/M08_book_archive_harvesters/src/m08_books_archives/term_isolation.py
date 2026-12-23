from collections.abc import Callable, Iterable, Sequence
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

type LanguageTerms = tuple[LanguageCode | None, tuple[str, ...]]
type TermSearch = Callable[[str, LanguageCode | None], tuple[DiscoveredCandidate, ...]]

CANONICAL_LANGUAGE_LABEL: str = "canonical"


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

    def _log_failure(self, language: LanguageCode | None, error: Exception) -> None:
        self.logger.event(
            self.module_id,
            "WARNING",
            "provider_term_failed",
            {
                "provider": self.provider_name,
                "language": language or CANONICAL_LANGUAGE_LABEL,
                "error_class": type(error).__name__,
            },
        )


def _dedupe_normalized_terms(terms: Sequence[str], excluded: set[str]) -> tuple[str, ...]:
    seen_local: set[str] = set()
    kept: list[str] = []
    for raw_term in terms:
        normalized = normalize_search_term(raw_term)
        if not normalized:
            continue
        folded = normalized.casefold()
        if folded in excluded or folded in seen_local:
            continue
        seen_local.add(folded)
        kept.append(raw_term)
    return tuple(kept)


def book_language_terms(query: HarvestQuery) -> tuple[LanguageTerms, ...]:
    groups: list[LanguageTerms] = []
    seen_book_terms: set[str] = set()
    for group in query.language_queries:
        deduped = _dedupe_normalized_terms(group.book_queries, set())
        for term in deduped:
            seen_book_terms.add(normalize_search_term(term).casefold())
        groups.append((group.language, deduped))
    canonical_terms = _dedupe_normalized_terms(query.canonical_work_queries, seen_book_terms)
    if canonical_terms:
        groups.append((None, canonical_terms))
    return tuple(groups)
