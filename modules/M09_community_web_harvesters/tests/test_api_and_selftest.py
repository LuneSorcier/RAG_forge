import json
from collections.abc import Mapping
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestQuery,
    LanguageQueries,
    ProviderResponseInvalid,
)
from m09_community_web.api import community_web_providers
from m09_community_web.backends_ddgs import DdgsClient, FixtureDdgsClient
from m09_community_web.cli import run_cli
from m09_community_web.contracts import WebProviderSettings


class StaticDdgsClient(DdgsClient):
    @override
    def text(self, query: str, region: str, max_results: int) -> tuple[Mapping[str, str], ...]:
        _ = (query, region, max_results)
        return (
            {
                "href": "https://example.org/recorded",
                "title": "Recorded Result",
                "body": "Recorded snippet text.",
            },
        )


def test_community_web_providers_surface_and_ranks(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        providers = community_web_providers(context)
        assert tuple(item.name for item in providers) == (
            "stack_exchange",
            "reddit",
            "wikipedia",
            "web_search",
        )
        assert tuple(item.priority_rank for item in providers) == (10, 11, 12, 13)


def test_community_web_providers_skips_web_search_when_backends_empty(tmp_path: Path) -> None:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        write_section(context, "providers.web", WebProviderSettings(backends=()))
        providers = community_web_providers(context)
        web_provider = providers[3]
        query = HarvestQuery(
            topic_slug="empty-web",
            language_queries=(
                LanguageQueries(
                    language="en",
                    academic_queries=(),
                    book_queries=(),
                    web_queries=("rag",),
                ),
            ),
            max_candidates_per_provider_language=5,
        )
        http = build_http_client(context, FixtureMode(kind="replay", directory=tmp_path))
        batch = run_harvest(context, query, (web_provider,), http)
        assert batch.provider_statuses[0].status == "skipped_unconfigured"


def test_fixture_ddgs_client_record_replay_and_errors(tmp_path: Path) -> None:
    recorder = FixtureDdgsClient(tmp_path, mode="record", live_client=StaticDdgsClient())
    recorded = recorder.text("rag", "us-en", 5)
    assert len(recorded) == 1

    replayer = FixtureDdgsClient(tmp_path, mode="replay")
    replayed = replayer.text("rag", "us-en", 5)
    assert replayed == recorded

    with pytest.raises(ProviderResponseInvalid):
        replayer.text("missing-query", "us-en", 5)

    fixture_files = list(tmp_path.glob("*.json"))
    fixture_files[0].write_text("{bad json", encoding="utf-8")
    with pytest.raises(ProviderResponseInvalid):
        replayer.text("rag", "us-en", 5)


def test_cli_selftest_passes_and_matches_golden_prefix(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    exit_code = run_cli(["self-test", "--root", str(tmp_path), "--report", str(report_path)])
    assert exit_code == 0
    checks = json.loads(report_path.read_text(encoding="utf-8"))
    assert len(checks) == 10
    assert all(item["passed"] is True for item in checks)
    golden_path = Path(__file__).resolve().parent / "acceptance.golden.txt"
    golden_sentences = [
        line.removeprefix("[PASS] ")
        for line in golden_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert [item["sentence"] for item in checks] == golden_sentences[:10]
