from pathlib import Path

from m06_harvest_core.contracts import HarvestQuery, LanguageQueries

MODULE_FOLDER_NAME: str = "M09_community_web_harvesters"
STACK_EXCHANGE_FIXTURE_DIR: str = "stack_exchange"
REDDIT_FIXTURE_DIR: str = "reddit"
WIKIPEDIA_FIXTURE_DIR: str = "wikipedia"
DDGS_FIXTURE_DIR: str = "ddgs"
WEB_QUOTA_FIXTURE_DIR: str = "web_quota_fallback"
WEB_DOCUMENT_FIXTURE_DIR: str = "web_document_search"

ENGLISH_COMMUNITY_TERM: str = "hybrid retrieval rag"
PORTUGUESE_COMMUNITY_TERM: str = "busca hibrida rag"
JAPANESE_WIKIPEDIA_TERM: str = "情報検索"
WEB_SECOND_TERM: str = "vector database bm25"
WEB_DOCUMENT_ACADEMIC_TERM: str = "hybrid retrieval rag"
WEB_DOCUMENT_GUIDE_TERM: str = "hybrid retrieval guide"
SEARXNG_SELFTEST_URL: str = "https://searxng.selftest.local"

STACK_EXCHANGE_RESULT_COUNT: int = 10
REDDIT_RESULT_COUNT: int = 5
WIKIPEDIA_RESULT_COUNT: int = 5
DDGS_RESULT_COUNT: int = 10


def stack_exchange_english_query() -> HarvestQuery:
    group = LanguageQueries(
        language="en",
        academic_queries=(),
        book_queries=(),
        web_queries=(ENGLISH_COMMUNITY_TERM,),
    )
    return HarvestQuery(
        topic_slug="community-rag-en",
        language_queries=(group,),
        max_candidates_per_provider_language=STACK_EXCHANGE_RESULT_COUNT,
    )


def stack_exchange_portuguese_query() -> HarvestQuery:
    english = LanguageQueries(
        language="en",
        academic_queries=(),
        book_queries=(),
        web_queries=(ENGLISH_COMMUNITY_TERM,),
    )
    portuguese = LanguageQueries(
        language="pt",
        academic_queries=(),
        book_queries=(),
        web_queries=(PORTUGUESE_COMMUNITY_TERM,),
    )
    return HarvestQuery(
        topic_slug="community-rag-pt",
        language_queries=(english, portuguese),
        max_candidates_per_provider_language=STACK_EXCHANGE_RESULT_COUNT,
    )


def reddit_fixture_query() -> HarvestQuery:
    group = LanguageQueries(
        language="en",
        academic_queries=(),
        book_queries=(),
        web_queries=(ENGLISH_COMMUNITY_TERM,),
    )
    return HarvestQuery(
        topic_slug="community-reddit-en",
        language_queries=(group,),
        max_candidates_per_provider_language=REDDIT_RESULT_COUNT,
    )


def wikipedia_japanese_query() -> HarvestQuery:
    group = LanguageQueries(
        language="ja",
        academic_queries=(JAPANESE_WIKIPEDIA_TERM,),
        book_queries=(),
        web_queries=(),
    )
    return HarvestQuery(
        topic_slug="community-wiki-ja",
        language_queries=(group,),
        max_candidates_per_provider_language=WIKIPEDIA_RESULT_COUNT,
    )


def web_default_query() -> HarvestQuery:
    group = LanguageQueries(
        language="en",
        academic_queries=(),
        book_queries=(),
        web_queries=(ENGLISH_COMMUNITY_TERM,),
    )
    return HarvestQuery(
        topic_slug="web-default-ddgs",
        language_queries=(group,),
        max_candidates_per_provider_language=DDGS_RESULT_COUNT,
    )


def web_quota_fallback_query() -> HarvestQuery:
    group = LanguageQueries(
        language="en",
        academic_queries=(),
        book_queries=(),
        web_queries=(ENGLISH_COMMUNITY_TERM, WEB_SECOND_TERM),
    )
    return HarvestQuery(
        topic_slug="web-quota-fallback",
        language_queries=(group,),
        max_candidates_per_provider_language=DDGS_RESULT_COUNT,
    )


def web_document_search_query() -> HarvestQuery:
    group = LanguageQueries(
        language="en",
        academic_queries=(WEB_DOCUMENT_ACADEMIC_TERM,),
        book_queries=(),
        web_queries=(WEB_DOCUMENT_GUIDE_TERM,),
    )
    return HarvestQuery(
        topic_slug="web-document-search",
        language_queries=(group,),
        max_candidates_per_provider_language=DDGS_RESULT_COUNT,
    )


def resolve_fixtures_dir(explicit_dir: Path | None = None) -> Path:
    if explicit_dir is not None:
        return explicit_dir
    package_candidate = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
    if package_candidate.is_dir():
        return package_candidate
    return Path.cwd() / "modules" / MODULE_FOLDER_NAME / "tests" / "fixtures"
