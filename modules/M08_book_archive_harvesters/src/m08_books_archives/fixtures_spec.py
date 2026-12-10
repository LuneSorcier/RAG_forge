from pathlib import Path

from m02_runtime.contracts import LanguageCode
from m06_harvest_core.contracts import HarvestQuery, LanguageQueries

ENGLISH_FIXTURE_TOPIC: str = "information-retrieval-books"
ENGLISH_FIXTURE_TERM: str = "information retrieval"
RUSSIAN_FIXTURE_TOPIC: str = "russian-information-retrieval-books"
RUSSIAN_FIXTURE_TERM: str = "информационный поиск"
OPEN_LIBRARY_RESULT_COUNT: int = 10
ARCHIVE_RESULT_COUNT: int = 8
MODULE_FOLDER_NAME: str = "M08_book_archive_harvesters"
OPEN_LIBRARY_FIXTURE_DIR: str = "open_library"
ARCHIVE_FIXTURE_DIR: str = "internet_archive"
ARCHIVE_OUTAGE_FIXTURE_DIR: str = "internet_archive_outage"
OPEN_LIBRARY_DAMAGED_FIXTURE_DIR: str = "open_library_damaged"


def _book_query(topic: str, language: LanguageCode, term: str, limit: int) -> HarvestQuery:
    return HarvestQuery(
        topic_slug=topic,
        language_queries=(
            LanguageQueries(
                language=language, academic_queries=(), book_queries=(term,), web_queries=()
            ),
        ),
        max_candidates_per_provider_language=limit,
    )


def english_fixture_query() -> HarvestQuery:
    return _book_query(ENGLISH_FIXTURE_TOPIC, "en", ENGLISH_FIXTURE_TERM, OPEN_LIBRARY_RESULT_COUNT)


def archive_fixture_query() -> HarvestQuery:
    return _book_query(ENGLISH_FIXTURE_TOPIC, "en", ENGLISH_FIXTURE_TERM, ARCHIVE_RESULT_COUNT)


def russian_fixture_query() -> HarvestQuery:
    return _book_query(RUSSIAN_FIXTURE_TOPIC, "ru", RUSSIAN_FIXTURE_TERM, OPEN_LIBRARY_RESULT_COUNT)


def resolve_fixtures_dir(explicit_dir: Path | None = None) -> Path:
    if explicit_dir is not None:
        return explicit_dir
    package_candidate = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
    if package_candidate.is_dir():
        return package_candidate
    return Path.cwd() / "modules" / MODULE_FOLDER_NAME / "tests" / "fixtures"
