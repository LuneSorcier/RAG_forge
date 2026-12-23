from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m11_staging_guard.api import NoExtendedAccess, limits_from_settings, open_staging_guard
from m11_staging_guard.contracts import DestinationPolicy, StagingSettings
from m15_pipeline.contracts import (
    BuildSummary,
    ImportLocalSourceCommand,
    PackNotFoundError,
    PipelineCommand,
)
from m15_pipeline.selftest.import_lab import (
    IMPORT_PACK_SLUG,
    LISTED_BOOK_ID,
    ImportRun,
    import_pack_reader,
    run_import_command,
    seed_import_pack,
)

SENTENCE: str = "Circles decide by consent and link to each other through double links. "
WORKER_LOST: str = "worker lost"


@pytest.fixture
def seeded_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    root = tmp_path / "app"
    root.mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as opened:
        seed_import_pack(opened)
        yield opened


def _import(
    context: RuntimeContext, command: ImportLocalSourceCommand
) -> tuple[BuildSummary, ImportRun]:
    run = run_import_command(context, command)
    assert isinstance(run.result, BuildSummary)
    assert run.files_left_in_staging == 0
    assert run.peak_staged_files <= 1
    return run.result, run


def _write_text(target: Path) -> None:
    target.write_text(f"# Circles\n\n{SENTENCE * 12}\n", encoding="utf-8")


def _missing(folder: Path) -> Path:
    return folder / "absent.pdf"


def _directory(folder: Path) -> Path:
    target = folder / "folder.pdf"
    target.mkdir()
    return target


def _empty(folder: Path) -> Path:
    target = folder / "empty.pdf"
    target.touch()
    return target


def _program(folder: Path) -> Path:
    target = folder / "tool.exe"
    target.write_bytes(b"MZ")
    return target


def _disguised_page(folder: Path) -> Path:
    target = folder / "page.txt"
    target.write_text(
        f"<!DOCTYPE html><html><body><p>{SENTENCE * 12}</p></body></html>", encoding="utf-8"
    )
    return target


def _disguised_pdf(folder: Path) -> Path:
    target = folder / "broken.pdf"
    target.write_text("this is not a pdf at all", encoding="utf-8")
    return target


@pytest.mark.parametrize(
    ("make_file", "message"),
    [
        (_missing, "could not be found"),
        (_directory, "not a file"),
        (_empty, "empty"),
        (_program, ".pdf, .epub, .md, .txt"),
        (_disguised_page, "do not match"),
        (_disguised_pdf, "could not be read"),
    ],
)
def test_unusable_files_are_refused_loudly_and_change_nothing(
    seeded_context: RuntimeContext,
    tmp_path: Path,
    make_file: Callable[[Path], Path],
    message: str,
) -> None:
    command = ImportLocalSourceCommand(
        topic_slug=IMPORT_PACK_SLUG,
        file_path=make_file(tmp_path),
        canonical_id=CanonicalSourceId(LISTED_BOOK_ID),
    )
    summary, _ = _import(seeded_context, command)
    assert (summary.status, summary.sources_committed) == ("failed", 0)
    assert summary.failure_message is not None
    assert message in summary.failure_message
    reader = import_pack_reader(seeded_context)
    assert [item.outcome for item in reader.list_sources()] == ["skipped_unavailable"]
    assert reader.reading_list().entries[0].status == "cataloged_full_text_needed"
    assert reader.summary().sealed
    log_text = seeded_context.logger.log_file.read_text(encoding="utf-8")
    assert "local_import_refused" in log_text


def test_oversized_file_is_refused_before_staging(
    seeded_context: RuntimeContext, tmp_path: Path
) -> None:
    write_section(seeded_context, "staging", StagingSettings(max_bytes=100))
    original = tmp_path / "large.txt"
    _write_text(original)
    command = ImportLocalSourceCommand(topic_slug=IMPORT_PACK_SLUG, file_path=original)
    summary, run = _import(seeded_context, command)
    assert summary.status == "failed"
    assert "100 bytes" in (summary.failure_message or "")
    assert run.peak_staged_files == 0


def test_bad_identifiers_are_refused(seeded_context: RuntimeContext, tmp_path: Path) -> None:
    original = tmp_path / "copy.txt"
    _write_text(original)
    for command in (
        ImportLocalSourceCommand(
            topic_slug=IMPORT_PACK_SLUG, file_path=original, isbn="9781949183000"
        ),
        ImportLocalSourceCommand(topic_slug=IMPORT_PACK_SLUG, file_path=original, doi="not-a-doi"),
    ):
        summary, _ = _import(seeded_context, command)
        assert summary.status == "failed"
        assert summary.failure_message is not None


def _link(link: Path, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        link.symlink_to(target)
    except OSError:
        real_resolve = Path.resolve

        def follow(path: Path, **options: bool) -> Path:
            return real_resolve(target if path == link else path, **options)

        monkeypatch.setattr(Path, "resolve", follow)


def test_link_to_a_refused_type_is_judged_by_its_target(
    seeded_context: RuntimeContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret.env"
    secret.write_text("KEY=value", encoding="utf-8")
    link = tmp_path / "innocent.txt"
    _link(link, secret, monkeypatch)
    command = ImportLocalSourceCommand(topic_slug=IMPORT_PACK_SLUG, file_path=link)
    summary, run = _import(seeded_context, command)
    assert summary.status == "failed"
    assert ".pdf, .epub, .md, .txt" in (summary.failure_message or "")
    assert run.peak_staged_files == 0
    assert "unsupported_format" in seeded_context.logger.log_file.read_text(encoding="utf-8")


def test_import_waits_its_turn_behind_a_running_build(
    seeded_context: RuntimeContext, tmp_path: Path
) -> None:
    original = tmp_path / "copy.txt"
    _write_text(original)
    command = ImportLocalSourceCommand(topic_slug=IMPORT_PACK_SLUG, file_path=original)
    policy = DestinationPolicy(user_agent="RAG-Forge/1.0")
    limits = limits_from_settings(seeded_context)
    with open_staging_guard(seeded_context, limits, policy, NoExtendedAccess()):
        summary, _ = _import(seeded_context, command)
    assert summary.status == "failed"
    assert "Another build" in (summary.failure_message or "")


def test_crash_during_extraction_still_clears_staging(
    seeded_context: RuntimeContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    staged_during_extract: list[int] = []

    def explode(*_: object) -> None:
        staged = [item for item in seeded_context.paths.staging_dir.iterdir() if item.is_file()]
        staged_during_extract.append(len(staged))
        raise RuntimeError(WORKER_LOST)

    monkeypatch.setattr("m15_pipeline.import_flow.extract", explode)
    original = tmp_path / "copy.txt"
    _write_text(original)
    command = ImportLocalSourceCommand(topic_slug=IMPORT_PACK_SLUG, file_path=original)
    with pytest.raises(RuntimeError, match="worker lost"):
        _import(seeded_context, command)
    assert staged_during_extract == [1]
    assert not any(seeded_context.paths.staging_dir.iterdir())


@pytest.mark.parametrize("topic_slug", ["no-such-pack", "../outside", ""])
def test_import_into_a_missing_pack_raises(
    seeded_context: RuntimeContext, tmp_path: Path, topic_slug: str
) -> None:
    original = tmp_path / "copy.txt"
    _write_text(original)
    with pytest.raises(PackNotFoundError):
        _import(seeded_context, ImportLocalSourceCommand(topic_slug=topic_slug, file_path=original))


def test_import_command_is_chosen_by_kind() -> None:
    adapter: TypeAdapter[PipelineCommand] = TypeAdapter(PipelineCommand)
    fields = {"kind": "import_local_source", "topic_slug": "x", "file_path": "a.pdf"}
    command = adapter.validate_python(fields)
    assert isinstance(command, ImportLocalSourceCommand)
    assert command.source_kind is None
    with pytest.raises(ValidationError):
        adapter.validate_python({**fields, "canonical_id": ""})
