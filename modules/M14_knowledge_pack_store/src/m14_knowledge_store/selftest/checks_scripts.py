from m02_runtime.contracts import CanonicalSourceId, LanguageCode
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.contracts import ChunkInput, PackOpenRequest, SourceCommitRecord
from m14_knowledge_store.selftest.lab import (
    SelfTestCheck,
    SelfTestLab,
    describe_hit,
    first_hit,
    make_check,
    sample_reader,
    search,
)
from m14_knowledge_store.writer import writer_session

S_UNSPACED: str = (
    'Searching "混合检索" finds the Chinese test text, "ハイブリッド" the Japanese one '
    'and "खोज" the Hindi one'
)
S_ARABIC: str = (
    'Searching Arabic "بحث" with and without short-vowel marks gives the same first result'
)
SCRIPT_SLUG: str = "m14-multiscript-test"
SCRIPT_TEXTS: tuple[tuple[LanguageCode, str], ...] = (
    ("zh", "混合检索把关键词排序和向量排序结合在一起。"),
    ("ja", "ハイブリッド検索はキーワードとベクトルを組み合わせます。"),
    ("hi", "हाइब्रिड खोज कीवर्ड और वेक्टर को एक साथ जोड़ती है।"),
    ("ar", "هذا بحث قصير عن الاسترجاع الهجين للنصوص."),
    ("en", "Gardening notes about tomatoes and watering schedules."),
)
UNSPACED_QUERIES: tuple[tuple[str, str], ...] = (
    ("混合检索", "zh"),
    ("ハイブリッド", "ja"),
    ("खोज", "hi"),
)


def _script_record(language: LanguageCode, text: str) -> SourceCommitRecord:
    return SourceCommitRecord(
        canonical_id=CanonicalSourceId(f"url:script{language}0000000000"),
        title=f"Script Test {language}",
        authors=("Script Author",),
        publication_year=None,
        doi=None,
        isbn=None,
        arxiv_id=None,
        license_label=None,
        source_kind="web_page",
        acquisition_channel="open_link",
        resolved_url=f"https://example.org/{language}.html",
        sha256_hex="cd" * 32,
        byte_size=len(text.encode("utf-8")),
        verdict_code="VALID_EMBEDDED_TEXT",
        language=language,
        linked_documents=(),
        full_markdown=f"{text}\n",
        chunks=(
            ChunkInput(chunk_index=0, heading_path=(), page_start=None, page_end=None, text=text),
        ),
    )


def build_script_pack(lab: SelfTestLab) -> None:
    request = PackOpenRequest(
        topic_slug=SCRIPT_SLUG, canonical_title="Scripts", brief_hash="scripts"
    )
    with writer_session(lab.context, request, FakeEmbeddingEngine()) as writer:
        for language, text in SCRIPT_TEXTS:
            writer.commit_source(_script_record(language, text))
        writer.seal()


def check_unspaced(lab: SelfTestLab) -> SelfTestCheck:
    build_script_pack(lab)
    reader = sample_reader(lab.context, SCRIPT_SLUG)
    found: list[str] = []
    passed = True
    for query, language in UNSPACED_QUERIES:
        hit = first_hit(search(reader, query))
        found.append(f"{query}->{describe_hit(hit)}")
        passed = passed and hit is not None and hit.source_title == f"Script Test {language}"
    return make_check(S_UNSPACED, "zh, ja and hi texts first", "; ".join(found), passed=passed)


def check_arabic(lab: SelfTestLab) -> SelfTestCheck:
    reader = sample_reader(lab.context, SCRIPT_SLUG)
    plain = first_hit(search(reader, "بحث"))
    voweled = first_hit(search(reader, "بَحْث"))
    passed = (
        plain is not None
        and voweled is not None
        and plain.chunk_id == voweled.chunk_id
        and plain.source_title == "Script Test ar"
    )
    actual = f"{describe_hit(plain)} vs {describe_hit(voweled)}"
    return make_check(S_ARABIC, "Script Test ar twice", actual, passed=passed)
