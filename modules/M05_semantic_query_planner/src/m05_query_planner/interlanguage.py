from collections.abc import Mapping

from m02_runtime.api import RuntimeContext, char_script
from m02_runtime.contracts import LanguageCode
from m05_query_planner.contracts import MODULE_ID, InterlanguageResolver, LocalizedQuerySet
from m05_query_planner.languages import expected_scripts_for
from m05_query_planner.queries import QUERIES_PER_CATEGORY
from m05_query_planner.script_purity import script_purity_failure

type NativeLabels = dict[LanguageCode, str]


def _is_native_label(language: LanguageCode, label: str) -> bool:
    expected = expected_scripts_for(language)
    return (
        any(char_script(char) in expected for char in label)
        and script_purity_failure(language, (label,)) is None
    )


def resolve_native_labels(
    context: RuntimeContext,
    resolver: InterlanguageResolver | None,
    anchors: tuple[str, ...],
    languages: tuple[LanguageCode, ...],
) -> NativeLabels:
    if resolver is None or not anchors:
        return {}
    context.cancel.raise_if_cancelled()
    found = resolver.resolve_labels(anchors[0], languages)
    labels = {language: found.get(language, "").strip() for language in languages}
    verified = {
        language: label for language, label in labels.items() if _is_native_label(language, label)
    }
    context.logger.event(
        MODULE_ID,
        "INFO",
        "interlanguage_labels_resolved",
        {
            "concept": anchors[0],
            "label_count": len(verified),
            "languages": ",".join(verified),
        },
    )
    return verified


def _with_label(label: str, queries: tuple[str, ...]) -> tuple[str, ...]:
    kept = queries[1:] if len(queries) >= QUERIES_PER_CATEGORY else queries
    return (label, *kept)


def _anchored_query_set(query_set: LocalizedQuerySet, label: str) -> LocalizedQuerySet:
    groups = (query_set.academic_queries, query_set.book_queries, query_set.web_queries)
    folded_label = label.casefold()
    if any(folded_label in query.casefold() for group in groups for query in group):
        return query_set
    academic, book, web = (_with_label(label, group) for group in groups)
    return LocalizedQuerySet(
        language=query_set.language, academic_queries=academic, book_queries=book, web_queries=web
    )


def anchor_query_sets(
    query_sets: tuple[LocalizedQuerySet, ...], labels: Mapping[LanguageCode, str]
) -> tuple[LocalizedQuerySet, ...]:
    return tuple(
        _anchored_query_set(item, labels[item.language]) if item.language in labels else item
        for item in query_sets
    )
