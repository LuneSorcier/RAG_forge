from pathlib import Path

from m06_harvest_core.contracts import HarvestQuery, LanguageQueries

ENGLISH_FIXTURE_TOPIC: str = "retrieval-augmented-generation"
ENGLISH_FIXTURE_TERM: str = "retrieval augmented generation"
JAPANESE_FIXTURE_TOPIC: str = "japanese-information-retrieval"
JAPANESE_FIXTURE_TERM: str = "情報検索"
PLOS_ONE_FIXTURE_DOI: str = "10.1371/journal.pone.0000308"
FIXTURE_RESULT_COUNT: int = 10
MODULE_FOLDER_NAME: str = "M07_scholarly_harvesters"


def english_fixture_query() -> HarvestQuery:
    return HarvestQuery(
        topic_slug=ENGLISH_FIXTURE_TOPIC,
        language_queries=(
            LanguageQueries(
                language="en",
                academic_queries=(ENGLISH_FIXTURE_TERM,),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=FIXTURE_RESULT_COUNT,
    )


def japanese_fixture_query() -> HarvestQuery:
    return HarvestQuery(
        topic_slug=JAPANESE_FIXTURE_TOPIC,
        language_queries=(
            LanguageQueries(
                language="ja",
                academic_queries=(JAPANESE_FIXTURE_TERM,),
                book_queries=(),
                web_queries=(),
            ),
        ),
        max_candidates_per_provider_language=FIXTURE_RESULT_COUNT,
    )


def resolve_fixtures_dir(explicit_dir: Path | None = None) -> Path:
    if explicit_dir is not None:
        return explicit_dir
    package_candidate = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
    if package_candidate.is_dir():
        return package_candidate
    return Path.cwd() / "modules" / MODULE_FOLDER_NAME / "tests" / "fixtures"
