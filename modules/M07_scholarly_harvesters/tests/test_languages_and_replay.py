import json
from pathlib import Path

import pytest
from pydantic import SecretStr

from m02_runtime.api import open_runtime, write_secret, write_section
from m02_runtime.contracts import (
    SUPPORTED_LANGUAGES,
    JsonValue,
    RuntimeOpenRequest,
)
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestSettings,
    ProviderHttpError,
)
from m07_scholarly.api import scholarly_providers, unpaywall_locator
from m07_scholarly.cli import run_cli
from m07_scholarly.fixtures_spec import (
    PLOS_ONE_FIXTURE_DOI,
    english_fixture_query,
    resolve_fixtures_dir,
)
from m07_scholarly.languages import (
    OPENALEX_LANGUAGE_CODES,
    PUBMED_LANGUAGE_NAMES,
    resolve_language,
)
from m07_scholarly.selftest.fake_http import FakeHttpClient, HttpCall


def test_all_33_languages_covered_by_tables_and_aliases() -> None:
    assert frozenset(SUPPORTED_LANGUAGES) == OPENALEX_LANGUAGE_CODES
    assert frozenset(PUBMED_LANGUAGE_NAMES) == frozenset(SUPPORTED_LANGUAGES)
    for code in SUPPORTED_LANGUAGES:
        assert resolve_language(code, "en") == (code, True)
        assert resolve_language(PUBMED_LANGUAGE_NAMES[code], "en") == (code, True)
    assert resolve_language("zh-CN", "en") == ("zh", True)
    assert resolve_language("https://openalex.org/languages/ja", "en") == ("ja", True)
    assert resolve_language("jpn", "en") == ("ja", True)
    assert resolve_language("chi", "en") == ("zh", True)
    assert resolve_language("ger", "en") == ("de", True)
    assert resolve_language("fre", "en") == ("fr", True)
    assert resolve_language("dut", "en") == ("nl", True)
    assert resolve_language("gre", "en") == ("el", True)
    assert resolve_language("rum", "en") == ("ro", True)
    assert resolve_language("tgl", "en") == ("tl", True)
    assert resolve_language("sv", "en") == (None, True)
    assert resolve_language(None, "ja") == ("ja", False)
    assert resolve_language("   ", "ar") == ("ar", False)


def test_provider_order_ranks_and_replay_from_committed_fixtures(tmp_path: Path) -> None:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="test@rag-forge.local"))
        write_secret(context, "RAG_FORGE_CORE_API_KEY", SecretStr("replay-test-core-key"))
        providers = scholarly_providers(context)
        assert [item.name for item in providers] == [
            "openalex",
            "crossref",
            "semantic_scholar",
            "pubmed",
            "arxiv",
            "core",
            "doaj",
        ]
        assert [item.priority_rank for item in providers] == [1, 2, 3, 4, 5, 6, 7]
        fixtures_dir = resolve_fixtures_dir()
        for provider in providers:
            mode = FixtureMode(kind="replay", directory=fixtures_dir / provider.name)
            http = build_http_client(context, mode)
            batch = run_harvest(context, english_fixture_query(), (provider,), http)
            assert batch.provider_statuses[0].status == "ok"
            assert len(batch.candidates) == 10
        unpaywall_mode = FixtureMode(kind="replay", directory=fixtures_dir / "unpaywall")
        links = unpaywall_locator(context).locate(
            PLOS_ONE_FIXTURE_DOI, build_http_client(context, unpaywall_mode)
        )
        assert len(links) == 2
        assert "type=printable" in links[0]


def test_unpaywall_propagates_server_errors(tmp_path: Path) -> None:
    def raise_server_error(call: HttpCall) -> JsonValue:
        raise ProviderHttpError(500, call.url)

    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        write_section(context, "harvest", HarvestSettings(contact_email="test@rag-forge.local"))
        locator = unpaywall_locator(context)
        http = FakeHttpClient(json_responder=raise_server_error)
        with pytest.raises(ProviderHttpError):
            locator.locate(PLOS_ONE_FIXTURE_DOI, http)


def test_cli_selftest_writes_all_ten_passing_checks(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    dummy_key = "sk-TEST-DUMMY-123"
    (config_dir / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={dummy_key}\n", encoding="utf-8"
    )
    report_file = tmp_path / "report.json"
    exit_code = run_cli(["self-test", "--root", str(tmp_path), "--report", str(report_file)])
    assert exit_code == 0
    checks = json.loads(report_file.read_text(encoding="utf-8"))
    assert len(checks) == 10
    assert all(item["passed"] is True for item in checks)
    logs = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert logs
    combined_logs = "\n".join(path.read_text(encoding="utf-8") for path in logs)
    assert '"M07"' in combined_logs
    assert dummy_key not in combined_logs
