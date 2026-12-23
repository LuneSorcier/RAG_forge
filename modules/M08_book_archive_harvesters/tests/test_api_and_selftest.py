import json
from pathlib import Path

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import FixtureMode
from m08_books_archives.api import book_archive_providers
from m08_books_archives.cli import run_cli
from m08_books_archives.fixtures_spec import english_fixture_query, resolve_fixtures_dir


def test_providers_order_and_identity(tmp_path: Path) -> None:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        providers = book_archive_providers(context)
    assert [item.name for item in providers] == [
        "open_library",
        "internet_archive",
        "google_books",
        "doab_oapen",
    ]
    assert [item.priority_rank for item in providers] == [8, 9, 10, 11]
    assert all(item.source_kinds == ("book",) for item in providers)
    assert all(item.supported_languages is None for item in providers)


def test_replay_reads_committed_fixtures(tmp_path: Path) -> None:
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as context:
        providers = book_archive_providers(context)
        library_dir = resolve_fixtures_dir() / "open_library"
        http = build_http_client(context, FixtureMode(kind="replay", directory=library_dir))
        batch = run_harvest(context, english_fixture_query(), providers[:1], http)
    assert batch.provider_statuses[0].status == "ok"
    assert len(batch.candidates) == 10
    assert all(item.isbn for item in batch.candidates)


def test_self_test_command_passes(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    exit_code = run_cli(["self-test", "--root", str(tmp_path), "--report", str(report)])
    checks = json.loads(report.read_text(encoding="utf-8"))
    assert [item["passed"] for item in checks] == [True] * 5, checks
    assert exit_code == 0
