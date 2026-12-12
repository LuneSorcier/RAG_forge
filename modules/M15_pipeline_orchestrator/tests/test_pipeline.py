from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m14_knowledge_store.api import write_sample_pack
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    PACK_EXISTS_MESSAGE,
    BuildCommand,
    BuildDefaults,
    BuildDefaultsCommand,
    BuildSummary,
    ConfigureLlmCommand,
    ListPacksCommand,
    ListPacksResult,
    OperatorDecision,
    OperatorNotice,
    OperatorPrompt,
    PackNotFoundError,
    PipelineCommand,
    PipelineEvent,
    PipelineResult,
    QueryCommand,
    ResumeCommand,
    SetupResult,
    SourceStarted,
)

TEST_KEY: str = "sk-unit-test-key-1234567"


class DonePrompt(OperatorPrompt):
    @override
    def ask(self, notice: OperatorNotice) -> OperatorDecision:
        _ = notice
        return OperatorDecision(action="done")


def _ignore_event(event: PipelineEvent) -> None:
    _ = event


@pytest.fixture
def context(tmp_path: Path) -> Iterator[RuntimeContext]:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        yield opened


def _run(context: RuntimeContext, command: BuildCommand | ResumeCommand) -> BuildSummary:
    result = run_command(context.for_job("test"), command, _ignore_event, DonePrompt())
    assert isinstance(result, BuildSummary)
    return result


def _info(context: RuntimeContext, command: PipelineCommand) -> PipelineResult:
    return run_command(context, command, _ignore_event, DonePrompt())


def test_full_auto_demo_build_backfills_the_rejected_source(context: RuntimeContext) -> None:
    events: list[PipelineEvent] = []
    command = BuildCommand(prompt="Offline Hybrid RAG", depth_profile="quick", demo="standard")
    result = run_command(context.for_job("test"), command, events.append, DonePrompt())
    assert isinstance(result, BuildSummary)
    assert (result.status, result.sources_committed, result.sources_rejected) == ("completed", 5, 1)
    assert result.topic_slug == "demo-offline-hybrid-rag"
    assert sum(1 for event in events if isinstance(event, SourceStarted)) == 6
    assert max(event.staging_files_active for event in events) <= 1
    assert not any(context.paths.staging_dir.iterdir())
    listed = _info(context, ListPacksCommand())
    assert isinstance(listed, ListPacksResult)
    assert [pack.sealed for pack in listed.packs] == [True]


def test_building_an_existing_pack_is_refused(context: RuntimeContext) -> None:
    write_sample_pack(context, "existing-sample-pack")
    result = _run(context, BuildCommand(prompt="Existing Sample Pack"))
    assert result.status == "failed"
    assert result.failure_message == PACK_EXISTS_MESSAGE


def test_resuming_a_missing_pack_fails(context: RuntimeContext) -> None:
    result = _run(context, ResumeCommand(topic_slug="no-such-pack"))
    assert result.status == "failed"
    assert result.failure_message is not None
    assert "no-such-pack" in result.failure_message


def test_querying_a_missing_pack_raises(context: RuntimeContext) -> None:
    with pytest.raises(PackNotFoundError):
        _info(context, QueryCommand(topic_slug="no-such-pack", query_text="hybrid"))


def test_build_defaults_come_from_settings(context: RuntimeContext) -> None:
    result = _info(context, BuildDefaultsCommand())
    assert isinstance(result, BuildDefaults)
    assert result.depth_profile == "standard"
    assert result.execution_mode == "full_auto"
    assert result.search_languages[0] == "en"


def test_llm_setup_saves_settings_and_key_without_logging_it(context: RuntimeContext) -> None:
    command = ConfigureLlmCommand.model_validate(
        {"preset": "custom", "base_url": "http://127.0.0.1:9/v1", "model": "m", "api_key": TEST_KEY}
    )
    result = _info(context, command)
    assert isinstance(result, SetupResult)
    assert result.saved
    assert not result.ai_service_reachable
    assert "127.0.0.1:9/v1" in context.paths.runtime_config_file.read_text(encoding="utf-8")
    assert TEST_KEY in context.paths.secrets_file.read_text(encoding="utf-8")
    assert TEST_KEY not in context.logger.log_file.read_text(encoding="utf-8")


def test_llm_setup_needs_a_model_for_hosted_presets(context: RuntimeContext) -> None:
    result = _info(context, ConfigureLlmCommand(preset="openai"))
    assert isinstance(result, SetupResult)
    assert not result.saved
    assert not context.paths.runtime_config_file.exists()
