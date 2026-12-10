import sys
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m08_books_archives.factory import build_book_archive_providers
from m08_books_archives.fixtures_spec import (
    archive_fixture_query,
    english_fixture_query,
    resolve_fixtures_dir,
    russian_fixture_query,
)
from m08_books_archives.providers_open_library import MODULE_ID, OPEN_LIBRARY_PROVIDER_NAME


def _record_query(
    context: RuntimeContext, provider: HarvestProvider, query: HarvestQuery, http: PoliteHttpClient
) -> bool:
    status = run_harvest(context, query, (provider,), http).provider_statuses[0]
    label = f"{provider.name}[{query.language_queries[0].language}]"
    sys.stdout.write(f"{label}: {status.status} ({status.candidate_count} candidates)\n")
    return status.status == "ok" and status.candidate_count > 0


def _record_provider(context: RuntimeContext, provider: HarvestProvider, root: Path) -> bool:
    mode = FixtureMode(kind="record", directory=root / provider.name)
    http = build_http_client(context, mode)
    if provider.name != OPEN_LIBRARY_PROVIDER_NAME:
        return _record_query(context, provider, archive_fixture_query(), http)
    english_ok = _record_query(context, provider, english_fixture_query(), http)
    russian_ok = _record_query(context, provider, russian_fixture_query(), http)
    return english_ok and russian_ok


def record_book_archive_fixtures(app_root: Path, fixtures_dir: Path | None = None) -> int:
    target_dir = resolve_fixtures_dir(fixtures_dir)
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    with open_runtime(request) as context:
        context.logger.event(
            MODULE_ID, "INFO", "record_fixtures_started", {"fixtures_dir": target_dir.as_posix()}
        )
        providers = build_book_archive_providers(context)
        outcomes = [_record_provider(context, item, target_dir) for item in providers]
        all_ok = all(outcomes)
        verdict = "PASS" if all_ok else "DEGRADED"
        context.logger.event(
            MODULE_ID,
            "INFO" if all_ok else "WARNING",
            "record_fixtures_finished",
            {"verdict": verdict},
        )
    sys.stdout.write(f"{verdict}\n")
    return 0 if all_ok else 1
