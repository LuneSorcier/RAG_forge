import shutil
from pathlib import Path
from typing import override

import pytest
from pydantic import ValidationError

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import LanguageCode, RunId, RuntimeOpenRequest
from m05_query_planner.contracts import BriefSettings
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    BuildDefaults,
    BuildDefaultsCommand,
    BuildSettings,
    BuildSummary,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    ProviderDiagnostic,
)

EXPECTED_DEFAULT_LANGUAGES: tuple[LanguageCode, ...] = ("en", "pt", "es", "fr", "de", "nl")


class _NoOpPrompt(OperatorPrompt):
    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="skip")


def test_build_settings_and_example_config_default_selected_languages(tmp_path: Path) -> None:
    assert BuildSettings().default_selected_languages == EXPECTED_DEFAULT_LANGUAGES
    example_yaml = Path(__file__).resolve().parents[3] / "config" / "runtime_config.example.yaml"
    (tmp_path / "config").mkdir()
    shutil.copyfile(example_yaml, tmp_path / "config" / "runtime_config.yaml")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        settings = ctx.section("build", BuildSettings)
        assert settings.default_selected_languages == EXPECTED_DEFAULT_LANGUAGES
        result = run_command(ctx, BuildDefaultsCommand(), lambda _event: None, _NoOpPrompt())
        assert isinstance(result, BuildDefaults)
        assert result.default_selected_languages == EXPECTED_DEFAULT_LANGUAGES
        assert len(result.search_languages) == 33


def test_build_defaults_backward_compat_and_filters_to_search_languages(tmp_path: Path) -> None:
    compat = BuildDefaults(
        search_languages=("en", "pt"), depth_profile="quick", execution_mode="full_auto"
    )
    assert compat.default_selected_languages == ()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        write_section(ctx, "brief", BriefSettings(search_languages=("en", "ja")))
        write_section(
            ctx, "build", BuildSettings(default_selected_languages=("en", "pt", "ja", "en"))
        )
        result = run_command(ctx, BuildDefaultsCommand(), lambda _event: None, _NoOpPrompt())
        assert isinstance(result, BuildDefaults)
        assert result.default_selected_languages == ("en", "ja")


def test_provider_diagnostic_and_build_summary_backward_compat() -> None:
    diag = ProviderDiagnostic(
        provider_name="openalex", status="ok", candidate_count=7, message=None
    )
    assert diag.provider_name == "openalex"
    assert diag.candidate_count == 7
    with pytest.raises(ValidationError):
        ProviderDiagnostic.model_validate(
            {"provider_name": "openalex", "status": "ok", "candidate_count": True}
        )
    summary = BuildSummary(
        run_id=RunId("20261222T000000Z-selftest-1234"),
        job_id=None,
        topic_slug="topic",
        status="completed",
        knowledge_pack_relpath="knowledge-bases/topic",
        sources_planned=1,
        sources_committed=1,
        sources_rejected=0,
        sources_skipped_unavailable=0,
        sources_deferred_human=0,
        sources_failed=0,
        sources_skipped_already_committed=0,
        runtime_log_relpath="app-runtime-logs/log.jsonl",
    )
    assert summary.ranking_mode is None
    assert summary.provider_diagnostics == ()
    populated = summary.model_copy(
        update={"ranking_mode": "hybrid_partial", "provider_diagnostics": (diag,)}
    )
    assert BuildSummary.model_validate_json(populated.model_dump_json()) == populated
