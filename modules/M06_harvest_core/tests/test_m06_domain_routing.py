import json
from collections.abc import Iterator
from pathlib import Path
from typing import Literal, override

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest, SourceKind
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestBatch,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
)
from m06_harvest_core.selftest.lab import harvest_query

type Profile = Literal[
    "stem_biomed", "stem_cs_physics", "social_governance_business", "humanities", "general"
]


class CountingProvider(HarvestProvider):
    def __init__(self, name: str) -> None:
        self._name = name
        self.queries: list[HarvestQuery] = []

    @property
    @override
    def name(self) -> str:
        return self._name

    @property
    @override
    def source_kinds(self) -> tuple[SourceKind, ...]:
        return ("academic_paper",)

    @property
    @override
    def priority_rank(self) -> int:
        return 5

    @property
    @override
    def supported_languages(self) -> frozenset[LanguageCode] | None:
        return None

    @override
    def search(
        self, query: HarvestQuery, http: PoliteHttpClient
    ) -> tuple[DiscoveredCandidate, ...]:
        _ = http
        self.queries.append(query)
        return ()


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _harvest(
    context: RuntimeContext, query: HarvestQuery, providers: list[CountingProvider]
) -> HarvestBatch:
    http = build_http_client(context, FixtureMode(kind="live"))
    return run_harvest(context, query, providers, http)


@pytest.mark.parametrize(
    ("profile", "searched"),
    [
        ("stem_biomed", {"openalex", "pubmed"}),
        ("stem_cs_physics", {"openalex", "stack_exchange"}),
        ("social_governance_business", {"openalex"}),
        ("humanities", {"openalex"}),
        ("general", {"openalex", "pubmed", "stack_exchange"}),
    ],
)
def test_domain_restricted_providers_only_run_for_their_domains(
    context: RuntimeContext, profile: Profile, searched: set[str]
) -> None:
    providers = [CountingProvider(name) for name in ("openalex", "pubmed", "stack_exchange")]
    query = harvest_query(("en",)).model_copy(update={"domain_profile": profile})
    batch = _harvest(context, query, providers)
    assert {item.name for item in providers if item.queries} == searched
    assert [item.provider_name for item in batch.provider_statuses] == [
        "openalex",
        "pubmed",
        "stack_exchange",
    ]
    skipped = [item for item in batch.provider_statuses if item.provider_name not in searched]
    for status in skipped:
        assert status.status == "ok"
        assert status.candidate_count == 0
        assert status.message is not None
        assert profile in status.message


def test_domain_skip_is_logged_as_a_structured_event(context: RuntimeContext) -> None:
    query = harvest_query(("en",)).model_copy(update={"domain_profile": "humanities"})
    _harvest(context, query, [CountingProvider("pubmed")])
    records = [
        json.loads(line)
        for line in context.logger.log_file.read_text(encoding="utf-8").splitlines()
    ]
    skipped = [item for item in records if item["event"] == "provider_skipped_domain"]
    assert len(skipped) == 1
    assert skipped[0]["level"] == "INFO"
    assert skipped[0]["payload"]["provider"] == "pubmed"
    assert skipped[0]["payload"]["domain_profile"] == "humanities"


def test_query_without_new_fields_keeps_every_provider(context: RuntimeContext) -> None:
    query = harvest_query(("en",))
    assert query.domain_profile == "general"
    assert query.mandatory_anchors == ()
    assert query.canonical_work_queries == ()
    pubmed = CountingProvider("pubmed")
    _harvest(context, query, [pubmed])
    assert len(pubmed.queries) == 1


def test_anchors_and_canonical_lookups_reach_providers(context: RuntimeContext) -> None:
    payload = harvest_query(("en",)).model_dump() | {
        "mandatory_anchors": ("Sociocracy",),
        "canonical_work_queries": ("Many Voices One Song Ted J. Rau",),
        "domain_profile": "social_governance_business",
    }
    provider = CountingProvider("open_library")
    _harvest(context, HarvestQuery.model_validate(payload), [provider])
    assert provider.queries[0].mandatory_anchors == ("Sociocracy",)
    assert provider.queries[0].canonical_work_queries == ("Many Voices One Song Ted J. Rau",)


def test_unknown_domain_profile_is_rejected() -> None:
    payload = harvest_query(("en",)).model_dump() | {"domain_profile": "astrology"}
    with pytest.raises(ValidationError):
        HarvestQuery.model_validate(payload)
