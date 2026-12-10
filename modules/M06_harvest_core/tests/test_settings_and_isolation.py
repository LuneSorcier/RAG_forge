from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import (
    Cancelled,
    ConfigInvalid,
    LanguageCode,
    RuntimeOpenRequest,
    SourceKind,
)
from m06_harvest_core import contracts
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestProvider,
    HarvestQuery,
    HarvestSettings,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderStatus,
    ProviderTimeout,
)
from m06_harvest_core.selftest.lab import harvest_query


class FailingProvider(HarvestProvider):
    def __init__(
        self, failure: BaseException | None, supported: frozenset[LanguageCode] | None = None
    ) -> None:
        self._failure = failure
        self._supported = supported
        self.calls = 0

    @property
    @override
    def name(self) -> str:
        return "probe"

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("web_page",)

    @property
    @override
    def priority_rank(self) -> int:
        return 13

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return self._supported

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        self.calls += 1
        if self._failure is not None:
            raise self._failure
        return ()


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def harvest(context: RuntimeContext, providers: list[HarvestProvider]) -> list[str]:
    http = build_http_client(context, FixtureMode(kind="replay", directory=None))
    batch = run_harvest(context, harvest_query(("en",)), providers, http)
    return [status.status for status in batch.provider_statuses]


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (ProviderHttpError(500, "https://a.example"), "error"),
        (ProviderRateLimited("busy"), "rate_limited"),
        (ProviderTimeout("slow"), "timeout"),
        (ProviderResponseInvalid("bad"), "error"),
    ],
)
def test_provider_errors_are_isolated(
    context: RuntimeContext, failure: Exception, expected: str
) -> None:
    assert harvest(context, [FailingProvider(failure), FailingProvider(None)]) == [expected, "ok"]


def test_cancelled_propagates(context: RuntimeContext) -> None:
    later = FailingProvider(None)
    with pytest.raises(Cancelled):
        harvest(context, [FailingProvider(Cancelled()), later])
    assert later.calls == 0


def test_cancel_token_stops_harvest(context: RuntimeContext) -> None:
    provider = FailingProvider(None)
    context.cancel.cancel()
    with pytest.raises(Cancelled):
        harvest(context, [provider])
    assert provider.calls == 0


def test_empty_providers_and_no_language_overlap(context: RuntimeContext) -> None:
    assert harvest(context, []) == []
    provider = FailingProvider(None, frozenset({"ja"}))
    assert harvest(context, [provider]) == ["ok"]


@pytest.mark.parametrize(
    "fields",
    [
        {"request_timeout_seconds": float("inf")},
        {"request_timeout_seconds": float("nan")},
        {"request_timeout_seconds": 0.0},
        {"per_host_min_interval_seconds": -1.0},
        {"per_host_min_interval_seconds": float("inf")},
        {"retry_after_cap_seconds": float("inf")},
        {"retry_after_cap_seconds": -1.0},
        {"max_retries": -1},
        {"max_retries": True},
        {"request_timeout_seconds": True},
        {"max_candidates_per_provider_language": False},
        {"contact_email": "me@example.org\r\nX-Injected: 1"},
        {"contact_email": "tab\there"},
    ],
)
def test_bad_harvest_settings_are_rejected(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        HarvestSettings.model_validate(fields)


def test_integer_seconds_are_accepted() -> None:
    settings = HarvestSettings.model_validate(
        {"request_timeout_seconds": 10, "retry_after_cap_seconds": 60}
    )
    assert settings.request_timeout_seconds == pytest.approx(10.0)


@pytest.mark.parametrize("count", [-1, True])
def test_bad_candidate_count_is_rejected(count: object) -> None:
    with pytest.raises(ValidationError):
        ProviderStatus.model_validate(
            {"provider_name": "p", "status": "ok", "candidate_count": count}
        )


def test_bad_section_raises_config_invalid(context: RuntimeContext) -> None:
    config = context.paths.runtime_config_file
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("harvest:\n  request_timeout_seconds: 0\n", encoding="utf-8")
    with pytest.raises(ConfigInvalid):
        context.section("harvest", HarvestSettings)


def test_contracts_do_not_reexport_runtime_vocabulary() -> None:
    assert {"JsonValue", "LanguageCode", "SourceKind"}.isdisjoint(contracts.__all__)
