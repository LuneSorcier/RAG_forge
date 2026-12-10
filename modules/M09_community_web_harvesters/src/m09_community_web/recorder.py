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
from m09_community_web.backends_ddgs import FixtureDdgsClient
from m09_community_web.factory import build_community_web_providers
from m09_community_web.fixtures_spec import (
    DDGS_FIXTURE_DIR,
    REDDIT_FIXTURE_DIR,
    STACK_EXCHANGE_FIXTURE_DIR,
    WIKIPEDIA_FIXTURE_DIR,
    reddit_fixture_query,
    resolve_fixtures_dir,
    stack_exchange_portuguese_query,
    web_default_query,
    wikipedia_japanese_query,
)
from m09_community_web.parsing import MODULE_ID
from m09_community_web.providers_reddit import REDDIT_PROVIDER_NAME
from m09_community_web.providers_stack_exchange import STACK_EXCHANGE_PROVIDER_NAME
from m09_community_web.providers_web_search import WEB_SEARCH_PROVIDER_NAME
from m09_community_web.providers_wikipedia import WIKIPEDIA_PROVIDER_NAME


def _record_query(
    context: RuntimeContext,
    provider: HarvestProvider,
    query: HarvestQuery,
    http: PoliteHttpClient,
) -> bool:
    status = run_harvest(context, query, (provider,), http).provider_statuses[0]
    sys.stdout.write(f"{provider.name}: {status.status} ({status.candidate_count} candidates)\n")
    return status.status == "ok" and status.candidate_count > 0


def _record_provider(
    context: RuntimeContext,
    provider: HarvestProvider,
    target_dir: Path,
) -> bool:
    plan = {
        STACK_EXCHANGE_PROVIDER_NAME: (
            STACK_EXCHANGE_FIXTURE_DIR,
            stack_exchange_portuguese_query(),
        ),
        REDDIT_PROVIDER_NAME: (REDDIT_FIXTURE_DIR, reddit_fixture_query()),
        WIKIPEDIA_PROVIDER_NAME: (WIKIPEDIA_FIXTURE_DIR, wikipedia_japanese_query()),
        WEB_SEARCH_PROVIDER_NAME: (DDGS_FIXTURE_DIR, web_default_query()),
    }
    selected = plan.get(provider.name)
    if selected is None:
        return False
    fixture_subdir, query = selected
    http = build_http_client(
        context, FixtureMode(kind="record", directory=target_dir / fixture_subdir)
    )
    return _record_query(context, provider, query, http)


def record_community_web_fixtures(app_root: Path, fixtures_dir: Path | None = None) -> int:
    target_dir = resolve_fixtures_dir(fixtures_dir)
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli")
    with open_runtime(request) as context:
        context.logger.event(
            MODULE_ID, "INFO", "record_fixtures_started", {"fixtures_dir": target_dir.as_posix()}
        )
        ddgs_recorder = FixtureDdgsClient(target_dir / DDGS_FIXTURE_DIR, mode="record")
        providers = build_community_web_providers(context, ddgs_client=ddgs_recorder)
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
