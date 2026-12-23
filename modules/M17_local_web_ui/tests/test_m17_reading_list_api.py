import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m15_pipeline.contracts import (
    BuildCommand,
    BuildSummary,
    EventSink,
    ImportLocalSourceCommand,
    OperatorPrompt,
    PipelineCommand,
    PipelineResult,
)
from m17_web_ui import services as web_services
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME, WebUiSettings

TEST_TOKEN: str = "pytest-m17-reading-token"
PACK_SLUG: str = "demo-web-reading"
SENTENCE: str = "Circles decide by consent and link to each other through double links. "


@pytest.fixture
def web_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as context:
        yield context


def _client(context: RuntimeContext) -> TestClient:
    return TestClient(
        assemble_app(context, TEST_TOKEN),
        base_url="http://127.0.0.1:8765",
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
        raise_server_exceptions=False,
    )


def _raw_files(context: RuntimeContext) -> list[str]:
    folders = (context.paths.staging_dir, context.paths.runtime_dir / "uploads")
    return [
        item.name
        for folder in folders
        if folder.is_dir()
        for item in folder.rglob("*")
        if item.is_file()
    ]


def _paused_pack(context: RuntimeContext) -> None:
    command = BuildCommand(
        prompt="Web reading", depth_profile="quick", demo="standard", execution_mode="review_plan"
    )
    web_services.run_info(context, command, BuildSummary)


class ImportProbe:
    def __init__(self, context: RuntimeContext, status: str = "completed") -> None:
        self._context = context
        self._status = status
        self.commands: list[ImportLocalSourceCommand] = []
        self.bodies: list[bytes] = []
        self.staged_during_run: list[int] = []

    def __call__(
        self,
        context: RuntimeContext,
        command: PipelineCommand,
        sink: EventSink,
        prompt: OperatorPrompt,
    ) -> PipelineResult:
        _ = (sink, prompt)
        assert isinstance(command, ImportLocalSourceCommand)
        self.commands.append(command)
        self.bodies.append(command.file_path.read_bytes())
        staging = context.paths.staging_dir
        self.staged_during_run.append(len(list(staging.iterdir())) if staging.is_dir() else 0)
        if self._status == "crash":
            raise RuntimeError(self._status)
        return BuildSummary.model_validate(
            {
                "run_id": context.run_id,
                "job_id": None,
                "topic_slug": command.topic_slug,
                "status": self._status,
                "knowledge_pack_relpath": "",
                "sources_planned": 1,
                "sources_committed": 1,
                "sources_rejected": 0,
                "sources_skipped_unavailable": 0,
                "sources_deferred_human": 0,
                "sources_failed": 0,
                "sources_skipped_already_committed": 0,
                "failure_message": None if self._status == "completed" else "Cannot read it",
                "runtime_log_relpath": "",
            }
        )


@pytest.fixture
def probe(web_context: RuntimeContext, monkeypatch: pytest.MonkeyPatch) -> ImportProbe:
    installed = ImportProbe(web_context)
    monkeypatch.setattr(web_services, "run_command", installed)
    return installed


def test_attached_file_flips_the_entry_to_indexed(web_context: RuntimeContext) -> None:
    _paused_pack(web_context)
    client = _client(web_context)
    listed = client.get(f"/api/packs/{PACK_SLUG}/reading-list")
    assert listed.status_code == 200
    body = listed.json()
    assert set(body) == {"topic_slug", "entries"}
    assert body["topic_slug"] == PACK_SLUG
    entry = body["entries"][0]
    assert entry["status"] == "cataloged_full_text_needed"
    assert entry["lookup_links"]
    reply = client.post(
        f"/api/packs/{PACK_SLUG}/import",
        params={"filename": "My Copy.md", "canonical_id": entry["canonical_id"]},
        content=f"# Copy\n\n{SENTENCE * 12}".encode(),
    )
    assert reply.status_code == 200, reply.text
    assert reply.json()["sources_committed"] == 1
    after = client.get(f"/api/packs/{PACK_SLUG}/reading-list").json()["entries"]
    assert [item["status"] for item in after if item["canonical_id"] == entry["canonical_id"]] == [
        "full_text_indexed"
    ]
    assert _raw_files(web_context) == []


def test_both_routes_need_the_token_and_a_local_origin(
    web_context: RuntimeContext, probe: ImportProbe
) -> None:
    client = TestClient(assemble_app(web_context, TEST_TOKEN), base_url="http://127.0.0.1:8765")
    path = f"/api/packs/{PACK_SLUG}"
    params = {"filename": "a.md"}
    assert client.get(f"{path}/reading-list").status_code == 403
    assert client.post(f"{path}/import", params=params, content=b"x").status_code == 403
    in_query = {**params, "token": TEST_TOKEN}
    assert client.post(f"{path}/import", params=in_query, content=b"x").status_code == 403
    foreign = {AUTH_HEADER_NAME: TEST_TOKEN, "Origin": "https://evil.example"}
    refused = client.post(f"{path}/import", params=params, content=b"x", headers=foreign)
    assert refused.status_code == 403
    assert probe.commands == []


@pytest.mark.parametrize("topic_slug", ["no-such-pack", "UPPER"])
def test_unknown_packs_are_not_found(web_context: RuntimeContext, topic_slug: str) -> None:
    client = _client(web_context)
    assert client.get(f"/api/packs/{topic_slug}/reading-list").status_code == 404
    reply = client.post(
        f"/api/packs/{topic_slug}/import", params={"filename": "a.md"}, content=b"text"
    )
    assert reply.status_code == 404
    assert _raw_files(web_context) == []


def test_encoded_traversal_in_the_pack_name_reaches_no_route(
    web_context: RuntimeContext, probe: ImportProbe
) -> None:
    client = _client(web_context)
    path = "/api/packs/..%2Foutside"
    assert client.get(f"{path}/reading-list").status_code == 404
    reply = client.post(f"{path}/import", params={"filename": "a.md"}, content=b"text")
    assert reply.status_code == 405
    assert probe.commands == []


@pytest.mark.parametrize(
    "filename",
    [
        "../../config/evil.pdf",
        "..\\..\\config\\evil.pdf",
        "C:\\Windows\\evil.pdf",
        "/etc/evil.pdf",
        "\u202eevil\x00.pdf",
        "CON.pdf",
    ],
)
def test_client_paths_never_choose_where_the_file_lands(
    web_context: RuntimeContext, probe: ImportProbe, filename: str
) -> None:
    reply = _client(web_context).post(
        f"/api/packs/{PACK_SLUG}/import", params={"filename": filename}, content=b"payload"
    )
    assert reply.status_code == 200, reply.text
    landed = probe.commands[0].file_path
    uploads = (web_context.paths.runtime_dir / "uploads").resolve()
    assert landed.resolve().is_relative_to(uploads)
    assert landed.suffix == ".pdf"
    assert landed.stem.upper() != "CON"
    assert probe.bodies == [b"payload"]
    assert probe.staged_during_run == [0]
    assert _raw_files(web_context) == []


def test_metadata_reaches_the_pipeline_command(
    web_context: RuntimeContext, probe: ImportProbe
) -> None:
    params: dict[str, str | list[str]] = {
        "filename": "Many Voices.epub",
        "title": "Many Voices One Song",
        "authors": ["Ted J. Rau", "Jerry Koch-Gonzalez"],
        "isbn": "9781949183009",
        "doi": "10.1000/x",
        "source_kind": "book",
    }
    reply = _client(web_context).post(
        f"/api/packs/{PACK_SLUG}/import", params=params, content=b"payload"
    )
    assert reply.status_code == 200, reply.text
    command = probe.commands[0]
    assert (command.topic_slug, command.canonical_id) == (PACK_SLUG, None)
    assert command.title == "Many Voices One Song"
    assert command.authors == ("Ted J. Rau", "Jerry Koch-Gonzalez")
    assert (command.isbn, command.doi) == ("9781949183009", "10.1000/x")
    assert command.source_kind == "book"


@pytest.mark.parametrize("filename", ["tool.exe", "secrets.env", "noextension", "a.pdf.html", ".."])
def test_unsupported_types_are_refused_before_anything_is_saved(
    web_context: RuntimeContext, probe: ImportProbe, filename: str
) -> None:
    reply = _client(web_context).post(
        f"/api/packs/{PACK_SLUG}/import", params={"filename": filename}, content=b"payload"
    )
    assert reply.status_code == 415
    assert ".epub" in reply.json()["detail"]
    assert probe.commands == []


def test_uploads_over_the_limit_are_refused_and_removed(
    web_context: RuntimeContext, probe: ImportProbe
) -> None:
    write_section(web_context, "web_ui", WebUiSettings(max_upload_bytes=10))
    client = _client(web_context)
    path = f"/api/packs/{PACK_SLUG}/import"
    declared = client.post(path, params={"filename": "a.pdf"}, content=b"x" * 11)
    assert declared.status_code == 413

    def undeclared() -> Iterator[bytes]:
        for _ in range(3):
            yield b"x" * 5

    streamed = client.post(path, params={"filename": "a.pdf"}, content=undeclared())
    assert streamed.status_code == 413
    assert probe.commands == []
    assert _raw_files(web_context) == []
    assert client.post(path, params={"filename": "a.pdf"}, content=b"x" * 10).status_code == 200


@pytest.mark.parametrize(("status", "code"), [("failed", 422), ("crash", 500)])
def test_failed_imports_are_reported_and_leave_no_upload(
    web_context: RuntimeContext, monkeypatch: pytest.MonkeyPatch, status: str, code: int
) -> None:
    failing = ImportProbe(web_context, status)
    monkeypatch.setattr(web_services, "run_command", failing)
    reply = _client(web_context).post(
        f"/api/packs/{PACK_SLUG}/import", params={"filename": "a.pdf"}, content=b"payload"
    )
    assert reply.status_code == code
    if status == "failed":
        assert reply.json()["detail"] == "Cannot read it"
    assert len(failing.commands) == 1
    assert _raw_files(web_context) == []
    log_text = web_context.logger.log_file.read_text(encoding="utf-8")
    events = [json.loads(line)["event"] for line in log_text.splitlines()]
    assert "upload_import_failed" in events
    assert "upload_removed" in events
