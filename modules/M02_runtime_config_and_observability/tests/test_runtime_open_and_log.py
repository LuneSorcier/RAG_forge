import json
import re
import threading
from dataclasses import fields
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest

RUN_ID_SHAPE = re.compile(r"^\d{8}T\d{6}Z-selftest-[0-9a-f]{4}$")


def _make_app(tmp_path: Path, secrets_text: str = "") -> Path:
    app_root = tmp_path / "app"
    (app_root / "config").mkdir(parents=True)
    (app_root / "config" / "secrets.env").write_text(secrets_text, encoding="utf-8")
    return app_root


def _read_log_lines(log_dir: Path) -> list[dict[str, object]]:
    log_files = sorted(log_dir.rglob("*.jsonl"))
    assert len(log_files) == 1
    return [json.loads(line) for line in log_files[0].read_text(encoding="utf-8").splitlines()]


def test_paths_are_fixed_names_inside_the_app_folder(tmp_path: Path) -> None:
    app_root = _make_app(tmp_path)
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")) as context:
        paths = context.paths
    root = app_root.resolve()
    assert paths.repo_root == root
    assert len(fields(paths)) == 15
    for field_info in fields(paths):
        assert getattr(paths, field_info.name).is_relative_to(root)
    assert paths.runtime_config_file == root / "config" / "runtime_config.yaml"
    assert paths.secrets_file == root / "config" / "secrets.env"
    assert paths.extended_sources_config_file == root / "config" / "extended_sources_config.yaml"
    assert paths.extended_sources_mirrors_file == root / "config" / "extended_sources_mirrors.txt"
    assert paths.selectors_manifest_file == root / "config" / "selectors.yaml"
    assert paths.selectors_local_file == root / "config" / "selectors.local.yaml"
    assert paths.locks_dir == root / ".runtime" / "locks"
    assert paths.models_dir == root / ".runtime" / "models"
    assert paths.browsers_dir == root / ".runtime" / "ms-playwright"
    assert paths.staging_dir == root / ".staging"
    assert paths.knowledge_bases_dir == root / "knowledge-bases"
    assert paths.app_runtime_logs_dir == root / "app-runtime-logs"


def test_cache_root_moves_only_models_and_browsers(tmp_path: Path) -> None:
    app_root = _make_app(tmp_path)
    cache_root = tmp_path / "shared-cache"
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="cli", cache_root=cache_root)
    with open_runtime(request) as context:
        paths = context.paths
    assert paths.models_dir == cache_root.resolve() / "models"
    assert paths.browsers_dir == cache_root.resolve() / "ms-playwright"
    assert paths.locks_dir == app_root.resolve() / ".runtime" / "locks"


def test_missing_app_folder_is_refused(tmp_path: Path) -> None:
    request = RuntimeOpenRequest(repo_root=tmp_path / "absent", process_kind="cli")
    with pytest.raises(NotADirectoryError, match="absent"), open_runtime(request):
        pass


def test_events_are_json_lines_with_the_run_identity(tmp_path: Path) -> None:
    app_root = _make_app(tmp_path)
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")) as context:
        context.logger.event("M07", "WARNING", "provider_slow", {"seconds": 3.5, "host": None})
        run_id = context.run_id
    assert RUN_ID_SHAPE.match(run_id)
    log_files = list((app_root / "app-runtime-logs").rglob("*.jsonl"))
    assert [item.name for item in log_files] == [f"{run_id}.jsonl"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", log_files[0].parent.name)
    records = _read_log_lines(app_root / "app-runtime-logs")
    events = [record["event"] for record in records]
    assert events == ["runtime_opened", "provider_slow", "runtime_closed"]
    slow = records[1]
    assert set(slow) == {
        "ts_utc",
        "run_id",
        "job_id",
        "process",
        "module_id",
        "level",
        "event",
        "payload",
    }
    assert slow["module_id"] == "M07"
    assert slow["level"] == "WARNING"
    assert slow["process"] == "selftest"
    assert slow["job_id"] is None
    assert slow["payload"] == {"seconds": 3.5, "host": None}
    assert str(slow["ts_utc"]).endswith("Z")


def test_values_from_secrets_file_never_reach_the_log(tmp_path: Path) -> None:
    secrets_text = 'RAG_FORGE_LLM_API_KEY=sk-TEST-DUMMY-123\nRAG_FORGE_EXA_API_KEY="q"\n'
    app_root = _make_app(tmp_path, secrets_text)
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")) as context:
        key = context.secret("RAG_FORGE_LLM_API_KEY")
        assert key is not None
        context.logger.event(
            "M03",
            "ERROR",
            f"failed with {key.get_secret_value()}",
            {f"header {key.get_secret_value()}": f"Bearer {key.get_secret_value()}"},
        )
    log_text = next((app_root / "app-runtime-logs").rglob("*.jsonl")).read_text(encoding="utf-8")
    assert "sk-TEST" not in log_text
    assert "Bearer ***" in log_text
    assert "RAG_FORGE_LLM_API_KEY" in log_text


def test_events_logged_after_close_are_still_written(tmp_path: Path) -> None:
    app_root = _make_app(tmp_path)
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")) as context:
        logger = context.logger
    logger.event("M15", "INFO", "late_event", {})
    events = [record["event"] for record in _read_log_lines(app_root / "app-runtime-logs")]
    assert events[-1] == "late_event"


def test_for_job_shares_the_run_but_has_its_own_job_and_cancel(tmp_path: Path) -> None:
    app_root = _make_app(tmp_path)
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="selftest")) as context:
        job = context.for_job("build")
        job.cancel.cancel()
        job.logger.event("M15", "INFO", "build_started", {})
        assert job.run_id == context.run_id
        assert job.paths == context.paths
        assert job.job_id is not None
        assert job.job_id.startswith("build-")
        assert job.job_id != context.for_job("build").job_id
        assert not context.cancel.is_cancelled()
    records = _read_log_lines(app_root / "app-runtime-logs")
    started = next(record for record in records if record["event"] == "build_started")
    assert started["job_id"] == job.job_id


def test_threads_sharing_a_logger_write_whole_lines(tmp_path: Path) -> None:
    app_root = _make_app(tmp_path)
    with open_runtime(RuntimeOpenRequest(repo_root=app_root, process_kind="web")) as context:

        def write_many(worker_index: int) -> None:
            job = context.for_job(f"worker{worker_index}")
            for event_index in range(50):
                job.logger.event("M17", "INFO", "tick", {"index": event_index})

        workers = [threading.Thread(target=write_many, args=(index,)) for index in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
    records = _read_log_lines(app_root / "app-runtime-logs")
    assert sum(1 for record in records if record["event"] == "tick") == 200
