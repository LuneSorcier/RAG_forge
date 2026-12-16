import hashlib
from collections.abc import Callable, Sequence

from pydantic import BaseModel, Field

from m02_runtime.contracts import CanonicalSourceId, LanguageCode, SourceKind
from m06_harvest_core.contracts import DiscoveredCandidate
from m10_acquisition_planner.contracts import DownloadLink
from m10_acquisition_planner.identifiers import (
    extract_arxiv_from_url,
    extract_doi_from_url,
    normalize_arxiv,
    normalize_doi,
    normalize_isbn,
    ordered_links,
    url_fingerprint,
)

FINGERPRINT_HEX_LENGTH: int = 16


class MergedSource(BaseModel, frozen=True, extra="forbid"):
    canonical_id: CanonicalSourceId = Field(description="Canonical Source Identity")
    priority_rank: int = Field(description="Lowest provider priority rank in the group")
    source_kind: SourceKind = Field(description="Kind taken from the best-ranked member")
    title: str = Field(description="Title taken from the best-ranked member")
    snippet: str = Field(description="Longest non-empty abstract or snippet in the group")
    authors: tuple[str, ...] = Field(
        description="First non-empty authors tuple in provider priority order"
    )
    publication_year: int | None = Field(
        description="First known publication year in provider priority order"
    )
    doi: str | None = Field(description="Chosen normalized DOI")
    isbn: str | None = Field(description="Chosen ISBN-13")
    arxiv_id: str | None = Field(description="Chosen arXiv id")
    license_label: str | None = Field(
        description="First known license label in provider priority order"
    )
    download_links: tuple[DownloadLink, ...] = Field(description="Open links, PDF first")
    providers: tuple[str, ...] = Field(description="Providers that found any member")
    language: LanguageCode | None = Field(description="Chosen language")
    language_from_record: bool = Field(description="Whether the language came from a record")


def _fallback_key(candidate: DiscoveredCandidate) -> str:
    return f"{candidate.provider_name}\0{candidate.title}\0{candidate.landing_url.strip()}"


def _resolve_doi(candidate: DiscoveredCandidate) -> str | None:
    direct = normalize_doi(candidate.doi)
    if direct is not None:
        return direct
    for url in (candidate.landing_url, *candidate.open_download_urls):
        extracted = extract_doi_from_url(url)
        if extracted is not None:
            return extracted
    return None


def _resolve_arxiv(candidate: DiscoveredCandidate) -> str | None:
    direct = normalize_arxiv(candidate.arxiv_id)
    if direct is not None:
        return direct
    for url in (candidate.landing_url, *candidate.open_download_urls):
        extracted = extract_arxiv_from_url(url)
        if extracted is not None:
            return extracted
    return None


def _identity_keys(candidate: DiscoveredCandidate) -> tuple[str, ...]:
    pairs = (
        ("doi", _resolve_doi(candidate)),
        ("isbn", normalize_isbn(candidate.isbn)),
        ("arxiv", _resolve_arxiv(candidate)),
        ("url", url_fingerprint(candidate.landing_url)),
    )
    keys = tuple(f"{kind}:{value}" for kind, value in pairs if value)
    return keys if keys else (f"fallback:{_fallback_key(candidate)}",)


def _find_root(parents: list[int], index: int) -> int:
    while parents[index] != index:
        parents[index] = parents[parents[index]]
        index = parents[index]
    return index


def group_candidates(
    candidates: Sequence[DiscoveredCandidate],
) -> tuple[tuple[DiscoveredCandidate, ...], ...]:
    parents = list(range(len(candidates)))
    owner_by_key: dict[str, int] = {}
    for index, candidate in enumerate(candidates):
        for key in _identity_keys(candidate):
            owner = owner_by_key.setdefault(key, index)
            left, right = _find_root(parents, owner), _find_root(parents, index)
            parents[max(left, right)] = min(left, right)
    groups: dict[int, list[DiscoveredCandidate]] = {}
    for index, candidate in enumerate(candidates):
        groups.setdefault(_find_root(parents, index), []).append(candidate)
    return tuple(tuple(members) for _, members in sorted(groups.items()))


def _best_value(
    members: Sequence[DiscoveredCandidate],
    extract: Callable[[DiscoveredCandidate], str | None],
) -> str | None:
    ranked = sorted(
        (member.provider_priority_rank, value)
        for member in members
        if (value := extract(member)) is not None
    )
    return ranked[0][1] if ranked else None


def _canonical_id(
    doi: str | None, isbn: str | None, arxiv: str | None, fingerprint: str | None
) -> CanonicalSourceId:
    if doi:
        return CanonicalSourceId(f"doi:{doi}")
    if isbn:
        return CanonicalSourceId(f"isbn:{isbn}")
    if arxiv:
        return CanonicalSourceId(f"arxiv:{arxiv}")
    digest = hashlib.sha256((fingerprint or "").encode("utf-8")).hexdigest()
    return CanonicalSourceId(f"url:{digest[:FINGERPRINT_HEX_LENGTH]}")


def _choose_language(members: Sequence[DiscoveredCandidate]) -> tuple[LanguageCode | None, bool]:
    for member in members:
        if member.language is not None and member.language_from_record:
            return member.language, True
    for member in members:
        if member.language is not None:
            return member.language, False
    return None, False


def _merged_links(members: Sequence[DiscoveredCandidate]) -> tuple[DownloadLink, ...]:
    urls = ordered_links(url for member in members for url in member.open_download_urls)
    return tuple(DownloadLink(url=url, channel="open_link") for url in urls)


def _best_snippet(ordered: Sequence[DiscoveredCandidate]) -> str:
    candidates = [
        (len(stripped), member.abstract_or_snippet)
        for member in ordered
        if (stripped := member.abstract_or_snippet.strip())
    ]
    if not candidates:
        return ordered[0].abstract_or_snippet
    return max(candidates, key=lambda pair: pair[0])[1]


def _best_authors(ordered: Sequence[DiscoveredCandidate]) -> tuple[str, ...]:
    for member in ordered:
        if any(author.strip() for author in member.authors):
            return member.authors
    return ()


def _best_year(ordered: Sequence[DiscoveredCandidate]) -> int | None:
    for member in ordered:
        if member.publication_year is not None:
            return member.publication_year
    return None


def _best_license(ordered: Sequence[DiscoveredCandidate]) -> str | None:
    for member in ordered:
        if member.license_label is not None and member.license_label.strip():
            return member.license_label
    return None


def merge_group(members: Sequence[DiscoveredCandidate]) -> MergedSource:
    ordered = sorted(members, key=lambda member: member.provider_priority_rank)
    lead = ordered[0]
    doi = _best_value(members, _resolve_doi)
    isbn = _best_value(members, lambda member: normalize_isbn(member.isbn))
    arxiv = _best_value(members, _resolve_arxiv)
    fingerprint = _best_value(members, lambda member: url_fingerprint(member.landing_url))
    if fingerprint is None:
        fingerprint = _fallback_key(lead)
    language, from_record = _choose_language(ordered)
    return MergedSource(
        canonical_id=_canonical_id(doi, isbn, arxiv, fingerprint),
        priority_rank=lead.provider_priority_rank,
        source_kind=lead.source_kind,
        title=lead.title,
        snippet=_best_snippet(ordered),
        authors=_best_authors(ordered),
        publication_year=_best_year(ordered),
        doi=doi,
        isbn=isbn,
        arxiv_id=arxiv,
        license_label=_best_license(ordered),
        download_links=_merged_links(ordered),
        providers=tuple(dict.fromkeys(member.provider_name for member in members)),
        language=language,
        language_from_record=from_record,
    )


def deduplicate(candidates: Sequence[DiscoveredCandidate]) -> tuple[MergedSource, ...]:
    return tuple(merge_group(members) for members in group_candidates(candidates))
