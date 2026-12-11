import dataclasses
import shutil

from m14_knowledge_store.packs import engine_factory_for, pack_dir_for
from m14_knowledge_store.selftest.lab import (
    SAMPLE_SLUG,
    SelfTestCheck,
    SelfTestLab,
    describe_hit,
    first_hit,
    make_check,
    narrow_factory,
    sample_reader,
    search,
)

S_HYBRID: str = 'Searching "hybrid search" returns "Sample Source B" first, with its page number'
S_ACCENTS: str = (
    'Searching "busca híbrida" with accents and "busca hibrida" without accents '
    "gives the same first result"
)
S_PUNCTUATION: str = "A search containing quotes, dashes and colons is answered, not refused"
S_MOVED: str = (
    "After moving the pack to another folder, the same search gives the same first result"
)
S_OTHER_MODEL: str = (
    "A pack built with a different embedding model falls back to keyword search "
    "instead of giving wrong results"
)
HYBRID_QUERY: str = "hybrid search"
PUNCTUATION_QUERIES: tuple[str, ...] = (
    'he said "hybrid" -- search: "unfinished',
    '- : "" ---',
    "hybrid:search AND -vector OR NEAR(",
)


def check_hybrid(lab: SelfTestLab) -> SelfTestCheck:
    response = search(sample_reader(lab.context), HYBRID_QUERY)
    hit = first_hit(response)
    passed = (
        hit is not None
        and hit.source_title == "Sample Source B"
        and hit.page_start is not None
        and response.retrieval_mode == "hybrid"
    )
    actual = f"{describe_hit(hit)} ({response.retrieval_mode})"
    return make_check(S_HYBRID, "Sample Source B with a page, hybrid", actual, passed=passed)


def check_accents(lab: SelfTestLab) -> SelfTestCheck:
    reader = sample_reader(lab.context)
    with_accents = first_hit(search(reader, "busca híbrida"))
    without_accents = first_hit(search(reader, "busca hibrida"))
    passed = (
        with_accents is not None
        and without_accents is not None
        and with_accents.chunk_id == without_accents.chunk_id
        and "busca" in with_accents.snippet
    )
    actual = f"{describe_hit(with_accents)} vs {describe_hit(without_accents)}"
    return make_check(S_ACCENTS, "the same Portuguese piece twice", actual, passed=passed)


def check_punctuation(lab: SelfTestLab) -> SelfTestCheck:
    reader = sample_reader(lab.context)
    responses = [search(reader, query) for query in PUNCTUATION_QUERIES]
    hit_counts = [len(response.hits) for response in responses]
    passed = hit_counts[0] > 0 and hit_counts[2] > 0
    return make_check(
        S_PUNCTUATION, "answers with results", f"hit counts {hit_counts}", passed=passed
    )


def check_moved(lab: SelfTestLab) -> SelfTestCheck:
    before = first_hit(search(sample_reader(lab.context), HYBRID_QUERY))
    other_root = lab.work_dir / "moved-elsewhere" / "knowledge-bases"
    target = other_root / SAMPLE_SLUG
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(pack_dir_for(lab.context, SAMPLE_SLUG), target)
    moved_paths = dataclasses.replace(lab.context.paths, knowledge_bases_dir=other_root)
    moved = dataclasses.replace(lab.context, paths=moved_paths)
    after = first_hit(search(sample_reader(moved), HYBRID_QUERY))
    passed = before is not None and after is not None and before.chunk_id == after.chunk_id
    actual = f"{describe_hit(before)} vs {describe_hit(after)}"
    return make_check(S_MOVED, "the same first piece", actual, passed=passed)


def check_other_model(lab: SelfTestLab) -> SelfTestCheck:
    modes: list[str] = []
    titles: list[str] = []
    for factory in (engine_factory_for(lab.context), narrow_factory):
        response = search(sample_reader(lab.context, SAMPLE_SLUG, factory), HYBRID_QUERY)
        modes.append(response.retrieval_mode)
        hit = first_hit(response)
        titles.append("none" if hit is None else hit.source_title)
    passed = modes == ["keyword_only"] * 2 and titles == ["Sample Source B"] * 2
    actual = f"modes {modes}, first {titles}"
    return make_check(S_OTHER_MODEL, "keyword_only twice, Sample Source B", actual, passed=passed)
