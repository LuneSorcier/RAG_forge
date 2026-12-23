import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from m02_runtime.api import RuntimeContext, slugify
from m02_runtime.contracts import CanonicalSourceId, SourceKind
from m05_query_planner.contracts import CanonicalWorkHint, CanonicalWorkKind
from m06_harvest_core.contracts import DiscoveredCandidate
from m10_acquisition_planner.contracts import AcquisitionPlan, PlannedSourceItem
from m14_knowledge_store.contracts import PackWriter, ReadingListEntry
from m15_pipeline.contracts import MODULE_ID
from m15_pipeline.lookup_links import WorkIdentity, lookup_links

NON_WORD_RUN: re.Pattern[str] = re.compile(r"[\W_]+")
SUBTITLE_BREAK: re.Pattern[str] = re.compile(r"\s*[:;\uff1a]\s*|\s+[-\u2013\u2014]\s+")
HINT_ID_PREFIX: str = "work:"
HINT_SOURCE_KINDS: MappingProxyType[CanonicalWorkKind, SourceKind] = MappingProxyType(
    {
        "book": "book",
        "paper": "academic_paper",
        "standard": "web_page",
        "website": "web_page",
    }
)


@dataclass(frozen=True)
class CanonicalHints:
    works: tuple[CanonicalWorkHint, ...] = ()
    landing_urls: Mapping[str, str] = MappingProxyType({})


def _title_key(title: str) -> str:
    return " ".join(NON_WORD_RUN.sub(" ", title.casefold()).split())


def _same_work(first_title: str, second_title: str) -> bool:
    if _title_key(first_title) == _title_key(second_title):
        return True
    first_parts = SUBTITLE_BREAK.split(first_title.strip(), maxsplit=1)
    second_parts = SUBTITLE_BREAK.split(second_title.strip(), maxsplit=1)
    both_have_subtitles = len(first_parts) > 1 and len(second_parts) > 1
    return not both_have_subtitles and _title_key(first_parts[0]) == _title_key(second_parts[0])


def hints_from_brief(
    works: tuple[CanonicalWorkHint, ...], candidates: Sequence[DiscoveredCandidate]
) -> CanonicalHints:
    landing_urls: dict[str, str] = {}
    for candidate in candidates:
        landing_urls.setdefault(_title_key(candidate.title), candidate.landing_url.strip())
    named = tuple(work for work in works if work.title.strip())
    return CanonicalHints(works=named, landing_urls=MappingProxyType(landing_urls))


def _hint_for(item: PlannedSourceItem, hints: CanonicalHints) -> CanonicalWorkHint | None:
    return next((work for work in hints.works if _same_work(work.title, item.title)), None)


def _is_canonical(item: PlannedSourceItem, hint: CanonicalWorkHint | None) -> bool:
    identified = any((item.isbn, item.doi, item.arxiv_id))
    return hint is not None or item.source_kind == "book" or identified


def _planned_entry(
    item: PlannedSourceItem, hint: CanonicalWorkHint | None, hints: CanonicalHints
) -> ReadingListEntry:
    landing_url = hints.landing_urls.get(_title_key(item.title))
    identity = WorkIdentity(
        title=item.title,
        source_kind=item.source_kind,
        authors=item.authors,
        isbn=item.isbn,
        doi=item.doi,
        arxiv_id=item.arxiv_id,
        urls=() if landing_url is None else (landing_url,),
    )
    hinted_rationale = "" if hint is None else hint.rationale
    return ReadingListEntry(
        canonical_id=item.canonical_id,
        title=item.title,
        authors=item.authors,
        publication_year=item.publication_year,
        source_kind=item.source_kind,
        isbn=item.isbn,
        doi=item.doi,
        rationale=hinted_rationale or item.relevance_rationale,
        status="cataloged_full_text_needed",
        lookup_links=lookup_links(identity),
    )


def _undiscovered_entry(work: CanonicalWorkHint) -> ReadingListEntry:
    source_kind = HINT_SOURCE_KINDS[work.work_kind]
    identity = WorkIdentity(title=work.title, source_kind=source_kind, authors=work.authors)
    return ReadingListEntry(
        canonical_id=CanonicalSourceId(f"{HINT_ID_PREFIX}{slugify(work.title)}"),
        title=work.title,
        authors=work.authors,
        publication_year=None,
        source_kind=source_kind,
        isbn=None,
        doi=None,
        rationale=work.rationale,
        status="cataloged_full_text_needed",
        lookup_links=lookup_links(identity),
    )


def _entries_for(plan: AcquisitionPlan, hints: CanonicalHints) -> tuple[ReadingListEntry, ...]:
    paired = tuple((item, _hint_for(item, hints)) for item in plan.items)
    planned = tuple(
        _planned_entry(item, hint, hints) for item, hint in paired if _is_canonical(item, hint)
    )
    found = frozenset(hint.title for _, hint in paired if hint is not None)
    missing = tuple(_undiscovered_entry(work) for work in hints.works if work.title not in found)
    return planned + missing


def catalog_plan(
    context: RuntimeContext, writer: PackWriter, plan: AcquisitionPlan, hints: CanonicalHints
) -> None:
    known = frozenset(entry.canonical_id for entry in writer.reading_list())
    fresh = tuple(entry for entry in _entries_for(plan, hints) if entry.canonical_id not in known)
    if fresh:
        writer.upsert_reading_list(fresh)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "reading_list_cataloged",
        {"topic_slug": plan.topic_slug, "added": len(fresh), "already_listed": len(known)},
    )
