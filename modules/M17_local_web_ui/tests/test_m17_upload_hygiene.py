import os
import queue
import shutil
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.contracts import BuildSummary, PipelineCommand, PipelineResult
from m17_web_ui import jobs, uploads
from m17_web_ui import services as web_services
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME

TEST_TOKEN: str = "pytest-m17-hygiene-token"
IMPORT_PATH: str = "/api/packs/sociocracy/import"
WAIT_SECONDS: float = 20.0


@pytest.fixture
def web_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as context:
        yield context


@pytest.fixture
def client(web_context: RuntimeContext) -> TestClient:
    return TestClient(
        assemble_app(web_context, TEST_TOKEN),
        base_url="http://127.0.0.1:8765",
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
        raise_server_exceptions=False,
    )


def _summary(context: RuntimeContext, status: str) -> BuildSummary:
    counts = ("planned", "committed", "rejected", "skipped_unavailable", "deferred_human")
    return BuildSummary.model_validate(
        {
            **{f"sources_{name}": 0 for name in counts},
            "run_id": context.run_id,
            "job_id": context.job_id,
            "topic_slug": "sociocracy",
            "status": status,
            "knowledge_pack_relpath": "",
            "sources_failed": 0,
            "sources_skipped_already_committed": 0,
            "failure_message": None if status == "completed" else "Cannot read it",
            "runtime_log_relpath": "",
        }
    )


class GatedRun:
    def __init__(self, status: str = "completed") -> None:
        self.entered: queue.Queue[str] = queue.Queue()
        self.release = threading.Event()
        self._status = status

    def __call__(
        self, context: RuntimeContext, command: PipelineCommand, *_: object
    ) -> PipelineResult:
        self.entered.put(command.kind)
        assert self.release.wait(WAIT_SECONDS)
        return _summary(context, self._status)


def _attach(client: TestClient) -> tuple[int, str]:
    reply = client.post(IMPORT_PATH, params={"filename": "a.pdf"}, content=b"payload")
    return reply.status_code, reply.text


def _start_build(client: TestClient) -> tuple[int, str]:
    reply = client.post("/api/builds", json={"prompt": "Consent"})
    return reply.status_code, reply.text


def _uploaded(context: RuntimeContext) -> list[Path]:
    folder = context.paths.runtime_dir / "uploads"
    return [item for item in folder.rglob("*") if item.is_file()]


def test_a_running_import_refuses_other_imports_and_builds(
    web_context: RuntimeContext, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = GatedRun()
    monkeypatch.setattr(web_services, "run_command", gate)
    monkeypatch.setattr(jobs, "run_command", gate)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(_attach, client)
        try:
            assert gate.entered.get(timeout=WAIT_SECONDS) == "import_local_source"
            second = pool.submit(_attach, client)
            build = pool.submit(_start_build, client)
            refused = [item.result(timeout=WAIT_SECONDS) for item in (second, build)]
            peak_uploads = len(_uploaded(web_context))
        finally:
            gate.release.set()
        assert first.result(timeout=WAIT_SECONDS)[0] == 200
    assert [code for code, _ in refused] == [409, 409]
    assert "A file import is already running" in refused[1][1]
    assert peak_uploads == 1
    assert _uploaded(web_context) == []
    assert _attach(client)[0] == 200


def test_import_is_refused_while_a_build_runs(
    web_context: RuntimeContext, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = GatedRun()
    monkeypatch.setattr(web_services, "run_command", gate)
    monkeypatch.setattr(jobs, "run_command", gate)
    try:
        assert _start_build(client)[0] == 200
        assert gate.entered.get(timeout=WAIT_SECONDS) == "build"
        refused_code, refused_text = _attach(client)
    finally:
        gate.release.set()
    assert refused_code == 409
    assert "A build is already running" in refused_text
    assert _uploaded(web_context) == []


@pytest.mark.parametrize(("status", "code"), [("completed", 500), ("failed", 422)])
def test_an_upload_that_cannot_be_removed_is_reported(
    web_context: RuntimeContext,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
    code: int,
) -> None:
    def locked(folder: Path) -> None:
        raise PermissionError(folder)

    gate = GatedRun(status)
    gate.release.set()
    monkeypatch.setattr(web_services, "run_command", gate)
    monkeypatch.setattr(uploads, "REMOVE_PAUSE_SECONDS", 0.0)
    with monkeypatch.context() as patched:
        patched.setattr(shutil, "rmtree", locked)
        reply_code, reply_text = _attach(client)
    assert reply_code == code
    leftover = _uploaded(web_context)
    assert len(leftover) == 1
    expected = leftover[0].parent.name if status == "completed" else "Cannot read it"
    assert expected in reply_text
    log_text = web_context.logger.log_file.read_text(encoding="utf-8")
    assert "upload_remove_failed" in log_text


def test_an_old_upload_that_vanishes_during_the_sweep_is_ignored(
    web_context: RuntimeContext, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = web_context.paths.runtime_dir / "uploads" / "upload-old"
    old.mkdir(parents=True)
    os.utime(old, (0, 0))
    real_stat = Path.stat

    def vanish_after_first_look(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        seen = real_stat(path, follow_symlinks=follow_symlinks)
        if path == old:
            old.rmdir()
        return seen

    gate = GatedRun()
    gate.release.set()
    monkeypatch.setattr(web_services, "run_command", gate)
    monkeypatch.setattr(Path, "stat", vanish_after_first_look)
    assert _attach(client)[0] == 200
