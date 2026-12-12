from collections.abc import Iterator
from pathlib import Path
from typing import override

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m10_acquisition_planner.api import plan_from_json
from m10_acquisition_planner.contracts import RankingSettings
from m14_knowledge_store.api import open_pack_reader, open_pack_writer, write_sample_pack
from m14_knowledge_store.contracts import PackOpenRequest, SourceOutcomeRecord
from m15_pipeline.api import run_command
from m15_pipeline.contracts import (
    PACK_EXISTS_MESSAGE,
    BuildCommand,
    BuildDefaults,
    BuildDefaultsCommand,
    BuildSummary,
    ConfigureLlmCommand,
    ConfirmPlanCommand,
    DoctorCommand,
    DoctorReport,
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
from m15_pipeline.demo.kit import open_demo_kit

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


def test_demo_build_commits_five_when_ranking_uses_small_batches(context: RuntimeContext) -> None:
    write_section(context, "ranking", RankingSettings(llm_batch_size=2))
    command = BuildCommand(prompt="Offline Hybrid RAG", depth_profile="quick", demo="standard")
    result = _run(context, command)
    assert (result.status, result.sources_committed, result.sources_rejected) == ("completed", 5, 1)


def test_blank_prompt_is_refused_before_any_model_is_loaded(context: RuntimeContext) -> None:
    result = _run(context, BuildCommand(prompt="   "))
    assert result.status == "failed"
    assert result.failure_message == "Please type a research topic"


def test_blank_demo_prompt_keeps_an_existing_demo_pack(context: RuntimeContext) -> None:
    first = BuildCommand(prompt="Offline Hybrid RAG", demo="standard")
    assert _run(context, first).status == "completed"
    assert _run(context, BuildCommand(prompt=" ", demo="standard")).status == "failed"
    listed = _info(context, ListPacksCommand())
    assert isinstance(listed, ListPacksResult)
    assert len(listed.packs) == 1


def _no_engine(model_id: str, dimensions: int) -> None:
    _ = (model_id, dimensions)


def _paused_demo(context: RuntimeContext) -> str:
    command = BuildCommand(
        prompt="Offline Hybrid RAG", demo="standard", execution_mode="review_plan"
    )
    paused = _run(context, command)
    assert paused.status == "paused_for_review"
    return paused.topic_slug


def test_pre_cancelled_acquisition_saves_nothing(context: RuntimeContext) -> None:
    slug = _paused_demo(context)
    job = context.for_job("test")
    job.cancel.cancel()
    result = run_command(job, ConfirmPlanCommand(topic_slug=slug), _ignore_event, DonePrompt())
    assert isinstance(result, BuildSummary)
    assert (result.status, result.sources_committed) == ("cancelled", 0)


def test_resume_reports_partial_when_a_earlier_source_failed(context: RuntimeContext) -> None:
    slug = _paused_demo(context)
    reader = open_pack_reader(context, slug, _no_engine)
    brief_hash = reader.get_manifest().brief_hash
    summary = reader.summary()
    request = PackOpenRequest(
        topic_slug=slug,
        canonical_title=summary.canonical_title,
        brief_hash=brief_hash,
        execution_mode=summary.execution_mode,
    )
    with open_demo_kit() as kit, open_pack_writer(context, request, kit.engine) as writer:
        text = writer.load_plan_text()
        assert text is not None
        item = plan_from_json(text).items[0]
        writer.record_outcome(
            SourceOutcomeRecord(
                canonical_id=item.canonical_id,
                title=item.title,
                authors=(),
                source_kind=item.source_kind,
                outcome="failed",
                reason_code="TEST_FAILURE",
                detail="earlier failure",
            )
        )
    result = run_command(
        context.for_job("test"), ConfirmPlanCommand(topic_slug=slug), _ignore_event, DonePrompt()
    )
    assert isinstance(result, BuildSummary)
    assert result.status == "partial_with_errors"


def test_padded_api_key_is_stripped_and_saved(context: RuntimeContext) -> None:
    command = ConfigureLlmCommand.model_validate(
        {
            "preset": "custom",
            "base_url": "http://127.0.0.1:9/v1",
            "model": "m",
            "api_key": f"  {TEST_KEY}  ",
        }
    )
    result = _info(context, command)
    assert isinstance(result, SetupResult)
    assert result.saved
    assert TEST_KEY in context.paths.secrets_file.read_text(encoding="utf-8")


def test_api_key_with_a_line_break_is_refused_without_writing_settings(
    context: RuntimeContext,
) -> None:
    command = ConfigureLlmCommand.model_validate(
        {
            "preset": "custom",
            "base_url": "http://127.0.0.1:9/v1",
            "model": "m",
            "api_key": f"{TEST_KEY}\nextra",
        }
    )
    result = _info(context, command)
    assert isinstance(result, SetupResult)
    assert not result.saved
    assert not context.paths.runtime_config_file.exists()


def test_doctor_provisioning_survives_ocr_download_errors(
    context: RuntimeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fail(ctx: RuntimeContext, scripts: object) -> object:
        _ = (ctx, scripts)
        raise OSError

    def _skip(ctx: RuntimeContext) -> None:
        _ = ctx

    monkeypatch.setattr("m15_pipeline.doctor.fetch_model", _skip)
    monkeypatch.setattr("m15_pipeline.doctor.fetch_ocr_models", _fail)
    report = _info(context, DoctorCommand(provision=True))
    assert isinstance(report, DoctorReport)
    assert len(report.checks) == 7
