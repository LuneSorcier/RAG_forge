import hashlib
from collections.abc import Callable, Sequence

from pydantic import BaseModel, Field

from m02_runtime.contracts import CanonicalSourceId, LanguageCode, SourceKind
from m06_harvest_core.contracts import DiscoveredCandidate
from m10_acquisition_planner.contracts import DownloadLink
from m10_acquisition_planner.identifiers import (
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
    snippet: str = Field(description="Abstract or snippet of the best-ranked member")
    authors: tuple[str, ...] = Field(description="Authors of the best-ranked member")
    publication_year: int | None = Field(description="Year of the best-ranked member")
    doi: str | None = Field(description="Chosen normalized DOI")
    isbn: str | None = Field(description="Chosen ISBN-13")
    arxiv_id: str | None = Field(description="Chosen arXiv id")
    license_label: str | None = Field(description="License of the best-ranked member")
    download_links: tuple[DownloadLink, ...] = Field(description="Open links, PDF first")
    providers: tuple[str, ...] = Field(description="Providers that found any member")
    language: LanguageCode | None = Field(description="Chosen language")
    language_from_record: bool = Field(description="Whether the language came from a record")


def _fallback_key(candidate: DiscoveredCandidate) -> str:
    return f"{candidate.provider_name}\0{candidate.title}\0{candidate.landing_url.strip()}"


def _has_identifier(candidate: DiscoveredCandidate) -> bool:
    return any(
        (
            normalize_doi(candidate.doi),
            normalize_isbn(candidate.isbn),
            normalize_arxiv(candidate.arxiv_id),
            url_fingerprint(candidate.landing_url),
        )
    )


def _identity_keys(candidate: DiscoveredCandidate) -> tuple[str, ...]:
    if not _has_identifier(candidate):
        return (f"fallback:{_fallback_key(candidate)}",)
    pairs = (
        ("doi", normalize_doi(candidate.doi)),
        ("isbn", normalize_isbn(candidate.isbn)),
        ("arxiv", normalize_arxiv(candidate.arxiv_id)),
        ("url", url_fingerprint(candidate.landing_url)),
    )
    return tuple(f"{kind}:{value}" for kind, value in pairs if value)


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


def merge_group(members: Sequence[DiscoveredCandidate]) -> MergedSource:
    ordered = sorted(members, key=lambda member: member.provider_priority_rank)
    lead = ordered[0]
    doi = _best_value(members, lambda member: normalize_doi(member.doi))
    isbn = _best_value(members, lambda member: normalize_isbn(member.isbn))
    arxiv = _best_value(members, lambda member: normalize_arxiv(member.arxiv_id))
    fingerprint = _best_value(members, lambda member: url_fingerprint(member.landing_url))
    if fingerprint is None:
        fingerprint = _fallback_key(lead)
    language, from_record = _choose_language(ordered)
    return MergedSource(
        canonical_id=_canonical_id(doi, isbn, arxiv, fingerprint),
        priority_rank=lead.provider_priority_rank,
        source_kind=lead.source_kind,
        title=lead.title,
        snippet=lead.abstract_or_snippet,
        authors=lead.authors,
        publication_year=lead.publication_year,
        doi=doi,
        isbn=isbn,
        arxiv_id=arxiv,
        license_label=lead.license_label,
        download_links=_merged_links(ordered),
        providers=tuple(dict.fromkeys(member.provider_name for member in members)),
        language=language,
        language_from_record=from_record,
    )


def deduplicate(candidates: Sequence[DiscoveredCandidate]) -> tuple[MergedSource, ...]:
    return tuple(merge_group(members) for members in group_candidates(candidates))
