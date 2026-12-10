from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field, SecretStr

from m02_runtime.api import RuntimeContext, write_secret, write_section
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestProvider,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m09_community_web.backends_ddgs import DdgsClient
from m09_community_web.contracts import CommunityProviderSettings
from m09_community_web.factory import build_community_web_providers
from m09_community_web.fixtures_spec import (
    REDDIT_FIXTURE_DIR,
    REDDIT_RESULT_COUNT,
    STACK_EXCHANGE_FIXTURE_DIR,
    STACK_EXCHANGE_RESULT_COUNT,
    WIKIPEDIA_FIXTURE_DIR,
    WIKIPEDIA_RESULT_COUNT,
    reddit_fixture_query,
    stack_exchange_english_query,
    stack_exchange_portuguese_query,
    wikipedia_japanese_query,
)
from m09_community_web.providers_reddit import REDDIT_PROVIDER_NAME
from m09_community_web.providers_stack_exchange import STACK_EXCHANGE_PROVIDER_NAME
from m09_community_web.providers_wikipedia import WIKIPEDIA_LICENSE, WIKIPEDIA_PROVIDER_NAME
from m09_community_web.selftest.spy_http import SpyHttpClient

STACK_EXCHANGE_SENTENCE: str = "Stack Exchange: 10 of 10 recorded answers read correctly"
PORTUGUESE_SO_SENTENCE: str = (
    "A Portuguese search also asks Stack Overflow in Portuguese (pt.stackoverflow)"
)
REDDIT_OK_SENTENCE: str = "Reddit with test credentials: 5 of 5 recorded threads read correctly"
REDDIT_SKIP_SENTENCE: str = "Reddit without credentials is skipped as not configured"
WIKIPEDIA_JA_SENTENCE: str = (
    "Wikipedia: 5 of 5 recorded Japanese results come from the Japanese edition, "
    "each with a page link and the CC BY-SA licence"
)


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


@dataclass(frozen=True)
class SelfTestSecrets:
    stack_exchange_key: str
    reddit_client_id: str
    reddit_client_secret: str
    tavily_api_key: str
    exa_api_key: str


@dataclass(frozen=True)
class SelfTestLab:
    context: RuntimeContext
    fixtures_dir: Path
    work_dir: Path
    secrets: SelfTestSecrets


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


def find_provider(
    context: RuntimeContext,
    provider_name: str,
    *,
    ddgs_client: DdgsClient | None = None,
) -> HarvestProvider:
    for provider in build_community_web_providers(context, ddgs_client=ddgs_client):
        if provider.name == provider_name:
            return provider
    message = f"Provider {provider_name} not registered"
    raise LookupError(message)


def _is_valid_community_candidate(
    candidate: DiscoveredCandidate, provider_name: str, language: str
) -> bool:
    return (
        candidate.provider_name == provider_name
        and candidate.source_kind == "web_community"
        and bool(candidate.title.strip())
        and candidate.landing_url.startswith("https://")
        and candidate.open_download_urls == (candidate.landing_url,)
        and candidate.language == language
    )


def _is_valid_japanese_wikipedia(candidate: DiscoveredCandidate) -> bool:
    has_wiki_link = candidate.landing_url.startswith("https://ja.wikipedia.org/wiki/")
    has_rest_link = len(candidate.open_download_urls) == 1 and candidate.open_download_urls[
        0
    ].startswith("https://ja.wikipedia.org/api/rest_v1/page/html/")
    return (
        candidate.provider_name == WIKIPEDIA_PROVIDER_NAME
        and candidate.source_kind == "web_page"
        and bool(candidate.title.strip())
        and has_wiki_link
        and has_rest_link
        and candidate.license_label == WIKIPEDIA_LICENSE
        and candidate.language == "ja"
    )


def check_stack_exchange_recorded(lab: SelfTestLab) -> SelfTestCheck:
    write_section(lab.context, "providers.community", CommunityProviderSettings())
    write_secret(
        lab.context, "RAG_FORGE_STACK_EXCHANGE_KEY", SecretStr(lab.secrets.stack_exchange_key)
    )
    provider = find_provider(lab.context, STACK_EXCHANGE_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / STACK_EXCHANGE_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, stack_exchange_english_query(), (provider,), spy_http)
    status = batch.provider_statuses[0].status
    valid = sum(
        1
        for item in batch.candidates
        if _is_valid_community_candidate(item, STACK_EXCHANGE_PROVIDER_NAME, "en")
    )
    used_secret = all("key" in call.secret_param_names for call in spy_http.calls)
    passed = (
        status == "ok"
        and len(batch.candidates) == STACK_EXCHANGE_RESULT_COUNT
        and valid == STACK_EXCHANGE_RESULT_COUNT
        and used_secret
    )
    return SelfTestCheck(
        sentence=STACK_EXCHANGE_SENTENCE,
        passed=passed,
        expected=f"status=ok, {STACK_EXCHANGE_RESULT_COUNT}/{STACK_EXCHANGE_RESULT_COUNT} answers",
        actual=f"status={status}, {valid}/{len(batch.candidates)} valid answers",
    )


def check_stack_exchange_portuguese(lab: SelfTestLab) -> SelfTestCheck:
    provider = find_provider(lab.context, STACK_EXCHANGE_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / STACK_EXCHANGE_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, stack_exchange_portuguese_query(), (provider,), spy_http)
    sites_asked = [call.params.get("site", "") for call in spy_http.calls]
    pt_candidates = [item for item in batch.candidates if item.language == "pt"]
    pt_valid = bool(pt_candidates) and all(
        "pt.stackoverflow.com" in item.landing_url for item in pt_candidates
    )
    status = batch.provider_statuses[0].status
    passed = status == "ok" and "pt.stackoverflow" in sites_asked and pt_valid
    return SelfTestCheck(
        sentence=PORTUGUESE_SO_SENTENCE,
        passed=passed,
        expected="status=ok, site 'pt.stackoverflow' requested with pt results",
        actual=f"status={status}, sites={sites_asked}, pt_count={len(pt_candidates)}",
    )


def check_reddit_with_credentials(lab: SelfTestLab) -> SelfTestCheck:
    write_secret(lab.context, "RAG_FORGE_REDDIT_CLIENT_ID", SecretStr(lab.secrets.reddit_client_id))
    write_secret(
        lab.context, "RAG_FORGE_REDDIT_CLIENT_SECRET", SecretStr(lab.secrets.reddit_client_secret)
    )
    provider = find_provider(lab.context, REDDIT_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / REDDIT_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, reddit_fixture_query(), (provider,), spy_http)
    status = batch.provider_statuses[0].status
    valid = sum(
        1
        for item in batch.candidates
        if _is_valid_community_candidate(item, REDDIT_PROVIDER_NAME, "en")
    )
    oauth_called = any(
        call.method == "POST" and call.form == {"grant_type": "client_credentials"}
        for call in spy_http.calls
    )
    passed = (
        status == "ok"
        and oauth_called
        and len(batch.candidates) == REDDIT_RESULT_COUNT
        and valid == REDDIT_RESULT_COUNT
    )
    return SelfTestCheck(
        sentence=REDDIT_OK_SENTENCE,
        passed=passed,
        expected=f"status=ok, oauth=True, {REDDIT_RESULT_COUNT}/{REDDIT_RESULT_COUNT} threads",
        actual=f"status={status}, oauth={oauth_called}, {valid}/{len(batch.candidates)} threads",
    )


def check_reddit_without_credentials(lab: SelfTestLab) -> SelfTestCheck:
    write_secret(lab.context, "RAG_FORGE_REDDIT_CLIENT_ID", SecretStr(""))
    write_secret(lab.context, "RAG_FORGE_REDDIT_CLIENT_SECRET", SecretStr(""))
    provider = find_provider(lab.context, REDDIT_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / REDDIT_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, reddit_fixture_query(), (provider,), spy_http)
    status = batch.provider_statuses[0].status
    passed = status == "skipped_unconfigured" and not batch.candidates and not spy_http.calls
    return SelfTestCheck(
        sentence=REDDIT_SKIP_SENTENCE,
        passed=passed,
        expected="status=skipped_unconfigured, 0 calls",
        actual=f"status={status}, calls={len(spy_http.calls)}",
    )


def check_wikipedia_japanese(lab: SelfTestLab) -> SelfTestCheck:
    provider = find_provider(lab.context, WIKIPEDIA_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / WIKIPEDIA_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, wikipedia_japanese_query(), (provider,), spy_http)
    status = batch.provider_statuses[0].status
    valid = sum(1 for item in batch.candidates if _is_valid_japanese_wikipedia(item))
    asked_ja = bool(spy_http.calls) and all(
        call.url == "https://ja.wikipedia.org/w/api.php" for call in spy_http.calls
    )
    passed = (
        status == "ok"
        and asked_ja
        and len(batch.candidates) == WIKIPEDIA_RESULT_COUNT
        and valid == WIKIPEDIA_RESULT_COUNT
    )
    return SelfTestCheck(
        sentence=WIKIPEDIA_JA_SENTENCE,
        passed=passed,
        expected=f"status=ok, ja edition, {WIKIPEDIA_RESULT_COUNT}/{WIKIPEDIA_RESULT_COUNT} valid",
        actual=f"status={status}, asked_ja={asked_ja}, {valid}/{len(batch.candidates)} valid",
    )
