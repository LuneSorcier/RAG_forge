import json
from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import LanguageCode, RuntimeOpenRequest, SourceKind
from m06_harvest_core.api import (
    build_http_client,
    resolve_contact_email,
    run_harvest,
    user_agent,
)
from m06_harvest_core.cli import run_cli
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    FixtureMode,
    HarvestProvider,
    HarvestQuery,
    HarvestSettings,
    PoliteHttpClient,
    ProviderNotConfigured,
)
from m06_harvest_core.selftest.lab import harvest_query
from m06_harvest_core.selftest.providers import as_language


class RecordingProvider(HarvestProvider):
    def __init__(
        self, name: str, supported: frozenset[LanguageCode] | None, failure: Exception | None = None
    ) -> None:
        self._name = name
        self._supported = supported
        self._failure = failure
        self.seen_languages: list[LanguageCode] = []

    @property
    @override
    def name(self) -> str:
        return self._name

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
        self.seen_languages.extend(item.language for item in query.language_queries)
        if self._failure is not None:
            raise self._failure
        return tuple(
            DiscoveredCandidate(
                provider_name=self._name,
                provider_priority_rank=13,
                source_kind="web_page",
                title=f"{self._name} {item.language}",
                authors=(),
                publication_year=None,
                doi=None,
                isbn=None,
                arxiv_id=None,
                landing_url=f"https://pages.invalid/{item.language}",
                open_download_urls=(),
                abstract_or_snippet="",
                license_label=None,
                language=item.language,
                language_from_record=False,
            )
            for item in query.language_queries
        )


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def test_providers_only_see_supported_languages(context: RuntimeContext) -> None:
    every = RecordingProvider("every", None)
    english = RecordingProvider("english", frozenset({"en"}))
    http = build_http_client(context, FixtureMode(kind="replay", directory=None))
    batch = run_harvest(context, harvest_query(("en", "ja", "ar")), [every, english], http)
    assert every.seen_languages == ["en", "ja", "ar"]
    assert english.seen_languages == ["en"]
    assert [item.language for item in batch.candidates] == ["en", "ja", "ar", "en"]


def test_failures_are_isolated(context: RuntimeContext) -> None:
    providers = [
        RecordingProvider("missing", None, ProviderNotConfigured("no key")),
        RecordingProvider("broken", None, KeyError("title")),
        RecordingProvider("fine", None),
    ]
    http = build_http_client(context, FixtureMode(kind="live"))
    batch = run_harvest(context, harvest_query(("en",)), providers, http)
    statuses = [
        (item.provider_name, item.status, item.candidate_count) for item in batch.provider_statuses
    ]
    assert statuses == [
        ("missing", "skipped_unconfigured", 0),
        ("broken", "error", 0),
        ("fine", "ok", 1),
    ]
    assert batch.provider_statuses[0].message == "no key"
    assert batch.topic_slug == "m06-selftest"


def test_user_agent_reads_contact_email(context: RuntimeContext) -> None:
    assert user_agent(context) == "RAG-Forge/1.0 (local research tool)"
    write_section(context, "harvest", HarvestSettings(contact_email="ops@example.org"))
    assert user_agent(context) == "RAG-Forge/1.0 (contact: ops@example.org)"


def test_ephemeral_contact_email_overrides_config_and_redacts(context: RuntimeContext) -> None:
    write_section(context, "harvest", HarvestSettings(contact_email="legacy@example.org"))
    before = context.paths.runtime_config_file.read_text(encoding="utf-8")
    resolved = resolve_contact_email(context, contact_email="  ephemeral+1@example.org ")
    assert resolved == "ephemeral+1@example.org"
    assert user_agent(context, contact_email="  ephemeral+1@example.org ") == (
        "RAG-Forge/1.0 (contact: ephemeral+1@example.org)"
    )
    assert context.paths.runtime_config_file.read_text(encoding="utf-8") == before
    assert "ephemeral+1@example.org" not in context.logger.redact_text("ephemeral+1@example.org")
    assert "ephemeral%2B1%40example.org" not in context.logger.redact_text(
        "ephemeral%2B1%40example.org"
    )
    assert resolve_contact_email(context, contact_email="   ") == "legacy@example.org"
    with pytest.raises(ValueError, match="valid email address"):
        resolve_contact_email(context, contact_email="not-an-email")


def test_record_language_outside_supported_set_is_unknown() -> None:
    assert as_language("ja") == "ja"
    assert as_language("xx") is None


def test_cli_selftest_writes_passing_report(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    exit_code = run_cli(["self-test", "--root", str(tmp_path), "--report", str(report_path)])
    checks = json.loads(report_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert len(checks) == 8
    assert all(item["passed"] is True for item in checks)
