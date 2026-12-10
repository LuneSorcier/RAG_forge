import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from m02_runtime.api import RuntimeContext
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestBatch,
    HarvestProvider,
    HarvestQuery,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m08_books_archives.factory import build_book_archive_providers
from m08_books_archives.fixtures_spec import (
    ARCHIVE_FIXTURE_DIR,
    ARCHIVE_OUTAGE_FIXTURE_DIR,
    ARCHIVE_RESULT_COUNT,
    OPEN_LIBRARY_DAMAGED_FIXTURE_DIR,
    OPEN_LIBRARY_FIXTURE_DIR,
    OPEN_LIBRARY_RESULT_COUNT,
    archive_fixture_query,
    english_fixture_query,
    russian_fixture_query,
)
from m08_books_archives.providers_internet_archive import ARCHIVE_PROVIDER_NAME
from m08_books_archives.providers_open_library import OPEN_LIBRARY_PROVIDER_NAME
from m08_books_archives.selftest.spy_http import SpyHttpClient

OPEN_LIBRARY_SENTENCE: str = "Open Library: 10 of 10 recorded results read correctly, with ISBNs"
ARCHIVE_SENTENCE: str = (
    "Internet Archive: 8 of 8 recorded results read correctly, with download links"
)
OUTAGE_SENTENCE: str = "An Internet Archive outage leaves the Open Library results intact"
DAMAGED_SENTENCE: str = (
    "A damaged recorded answer from Open Library is marked as an error, "
    "and Internet Archive results are kept"
)
RUSSIAN_SENTENCE: str = (
    'An Open Library search in Russian asks for Russian-language books (code "rus")'
)
ALLOWED_DOWNLOAD_SUFFIXES: tuple[str, ...] = (".pdf", ".epub", ".txt")


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


@dataclass(frozen=True)
class SelfTestLab:
    context: RuntimeContext
    fixtures_dir: Path
    work_dir: Path


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        ProviderNotConfigured,
        ProviderRateLimited,
        ProviderTimeout,
        ProviderResponseInvalid,
        ProviderHttpError,
    ) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )


def _find_provider(lab: SelfTestLab, name: str) -> HarvestProvider:
    for item in build_book_archive_providers(lab.context):
        if item.name == name:
            return item
    message = f"Provider {name} not registered"
    raise LookupError(message)


def _merged_dir(lab: SelfTestLab, label: str, sources: tuple[str, ...]) -> Path:
    target = lab.work_dir / label
    target.mkdir(parents=True, exist_ok=True)
    for source_name in sources:
        for fixture_file in (lab.fixtures_dir / source_name).glob("*.json"):
            shutil.copy2(fixture_file, target / fixture_file.name)
    return target


def _replay_batch(
    lab: SelfTestLab, directory: Path, names: tuple[str, ...], query: HarvestQuery
) -> HarvestBatch:
    providers = tuple(_find_provider(lab, name) for name in names)
    http = build_http_client(lab.context, FixtureMode(kind="replay", directory=directory))
    return run_harvest(lab.context, query, providers, http)


def _has_basics(candidate: DiscoveredCandidate, provider_name: str) -> bool:
    return (
        candidate.provider_name == provider_name
        and candidate.source_kind == "book"
        and bool(candidate.title.strip())
        and candidate.landing_url.startswith("https://")
        and candidate.language == "en"
    )


def _is_open_library_valid(candidate: DiscoveredCandidate) -> bool:
    return _has_basics(candidate, OPEN_LIBRARY_PROVIDER_NAME) and candidate.isbn is not None


def _is_archive_valid(candidate: DiscoveredCandidate) -> bool:
    links = candidate.open_download_urls
    return (
        _has_basics(candidate, ARCHIVE_PROVIDER_NAME)
        and bool(links)
        and all(link.lower().endswith(ALLOWED_DOWNLOAD_SUFFIXES) for link in links)
    )


def _statuses(batch: HarvestBatch) -> dict[str, tuple[str, int]]:
    return {
        item.provider_name: (item.status, item.candidate_count) for item in batch.provider_statuses
    }


def check_open_library(lab: SelfTestLab) -> SelfTestCheck:
    directory = lab.fixtures_dir / OPEN_LIBRARY_FIXTURE_DIR
    batch = _replay_batch(lab, directory, (OPEN_LIBRARY_PROVIDER_NAME,), english_fixture_query())
    valid = sum(1 for item in batch.candidates if _is_open_library_valid(item))
    status = batch.provider_statuses[0].status
    passed = status == "ok" and len(batch.candidates) == valid == OPEN_LIBRARY_RESULT_COUNT
    return SelfTestCheck(
        sentence=OPEN_LIBRARY_SENTENCE,
        passed=passed,
        expected=f"status=ok, {OPEN_LIBRARY_RESULT_COUNT} valid books with ISBNs",
        actual=f"status={status}, {valid}/{len(batch.candidates)} valid books with ISBNs",
    )


def check_archive(lab: SelfTestLab) -> SelfTestCheck:
    directory = lab.fixtures_dir / ARCHIVE_FIXTURE_DIR
    batch = _replay_batch(lab, directory, (ARCHIVE_PROVIDER_NAME,), archive_fixture_query())
    valid = sum(1 for item in batch.candidates if _is_archive_valid(item))
    status = batch.provider_statuses[0].status
    passed = status == "ok" and len(batch.candidates) == valid == ARCHIVE_RESULT_COUNT
    return SelfTestCheck(
        sentence=ARCHIVE_SENTENCE,
        passed=passed,
        expected=f"status=ok, {ARCHIVE_RESULT_COUNT} valid items with PDF/EPUB/text links",
        actual=f"status={status}, {valid}/{len(batch.candidates)} valid items",
    )


def check_archive_outage(lab: SelfTestLab) -> SelfTestCheck:
    sources = (OPEN_LIBRARY_FIXTURE_DIR, ARCHIVE_OUTAGE_FIXTURE_DIR)
    directory = _merged_dir(lab, "outage", sources)
    names = (OPEN_LIBRARY_PROVIDER_NAME, ARCHIVE_PROVIDER_NAME)
    statuses = _statuses(_replay_batch(lab, directory, names, english_fixture_query()))
    library = statuses.get(OPEN_LIBRARY_PROVIDER_NAME)
    archive = statuses.get(ARCHIVE_PROVIDER_NAME)
    passed = library == ("ok", OPEN_LIBRARY_RESULT_COUNT)
    passed = passed and archive is not None and archive[0] == "error"
    return SelfTestCheck(
        sentence=OUTAGE_SENTENCE,
        passed=passed,
        expected=f"open_library=('ok', {OPEN_LIBRARY_RESULT_COUNT}), internet_archive=error",
        actual=f"open_library={library}, internet_archive={archive}",
    )


def check_damaged_open_library(lab: SelfTestLab) -> SelfTestCheck:
    sources = (OPEN_LIBRARY_DAMAGED_FIXTURE_DIR, ARCHIVE_FIXTURE_DIR)
    directory = _merged_dir(lab, "damaged", sources)
    names = (OPEN_LIBRARY_PROVIDER_NAME, ARCHIVE_PROVIDER_NAME)
    statuses = _statuses(_replay_batch(lab, directory, names, archive_fixture_query()))
    library = statuses.get(OPEN_LIBRARY_PROVIDER_NAME)
    archive = statuses.get(ARCHIVE_PROVIDER_NAME)
    passed = library is not None and library[0] == "error"
    passed = passed and archive == ("ok", ARCHIVE_RESULT_COUNT)
    return SelfTestCheck(
        sentence=DAMAGED_SENTENCE,
        passed=passed,
        expected=f"open_library=error, internet_archive=('ok', {ARCHIVE_RESULT_COUNT})",
        actual=f"open_library={library}, internet_archive={archive}",
    )


def check_russian_open_library(lab: SelfTestLab) -> SelfTestCheck:
    provider = _find_provider(lab, OPEN_LIBRARY_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / OPEN_LIBRARY_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, russian_fixture_query(), (provider,), spy_http)
    queries = [call.params.get("q", "") for call in spy_http.calls]
    asked_rus = bool(queries) and all(item.endswith(" language:rus") for item in queries)
    labelled_ru = bool(batch.candidates) and all(item.language == "ru" for item in batch.candidates)
    status = batch.provider_statuses[0].status
    return SelfTestCheck(
        sentence=RUSSIAN_SENTENCE,
        passed=status == "ok" and asked_rus and labelled_ru,
        expected="every q ends with 'language:rus', status=ok, results labelled ru",
        actual=f"q={queries}, status={status}, {len(batch.candidates)} results",
    )
