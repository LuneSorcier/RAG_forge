import sys
from pathlib import Path

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestProvider,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m07_scholarly.factory import build_scholarly_providers, build_unpaywall_locator
from m07_scholarly.fixtures_spec import (
    PLOS_ONE_FIXTURE_DOI,
    english_fixture_query,
    japanese_fixture_query,
    resolve_fixtures_dir,
)
from m07_scholarly.providers_openalex import MODULE_ID


def _record_single_provider(
    context: RuntimeContext,
    provider: HarvestProvider,
    fixtures_root: Path,
) -> bool:
    mode = FixtureMode(kind="record", directory=fixtures_root / provider.name)
    http = build_http_client(context, mode)
    batch = run_harvest(context, english_fixture_query(), (provider,), http)
    status = batch.provider_statuses[0]
    sys.stdout.write(f"{provider.name}: {status.status} ({status.candidate_count} candidates)\n")
    ok = status.status == "ok" and status.candidate_count > 0
    if provider.name == "openalex" and ok:
        ja_batch = run_harvest(context, japanese_fixture_query(), (provider,), http)
        ja_status = ja_batch.provider_statuses[0]
        sys.stdout.write(
            f"openalex[ja]: {ja_status.status} ({ja_status.candidate_count} candidates)\n"
        )
        ok = ok and ja_status.status == "ok" and ja_status.candidate_count > 0
    return ok


def _record_unpaywall(context: RuntimeContext, fixtures_root: Path) -> bool:
    locator = build_unpaywall_locator(context)
    mode = FixtureMode(kind="record", directory=fixtures_root / "unpaywall")
    http = build_http_client(context, mode)
    try:
        links = locator.locate(PLOS_ONE_FIXTURE_DOI, http)
    except (
        ProviderNotConfigured,
        ProviderRateLimited,
        ProviderTimeout,
        ProviderResponseInvalid,
        ProviderHttpError,
    ) as error:
        sys.stdout.write(f"unpaywall: error ({error})\n")
        return False
    sys.stdout.write(f"unpaywall: ok ({len(links)} links)\n")
    return len(links) > 0


def record_scholarly_fixtures(app_root: Path, fixtures_dir: Path | None = None) -> int:
    target_dir = resolve_fixtures_dir(fixtures_dir)
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    with open_runtime(request) as context:
        context.logger.event(
            MODULE_ID, "INFO", "record_fixtures_started", {"fixtures_dir": target_dir.as_posix()}
        )
        providers = build_scholarly_providers(context)
        outcomes = [_record_single_provider(context, item, target_dir) for item in providers]
        outcomes.append(_record_unpaywall(context, target_dir))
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
