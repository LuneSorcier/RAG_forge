import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import override
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m10_acquisition_planner.contracts import DownloadLink, PlannedSourceItem
from m11_staging_guard.api import NoExtendedAccess, open_staging_guard
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    DownloadLimits,
    StagedArtifact,
    StagingGuard,
    StagingOutcome,
)
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest
from m15_pipeline.contracts import BuildSettings, PipelineEvent
from m15_pipeline.conversions import extraction_request, single_link_target
from m15_pipeline.demo.content import HYBRID_PAGE
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.events import EventEmitter
from m15_pipeline.source_runner import SourceRunner, SourceRunSetup

type RouteMap = dict[str, tuple[HTTPStatus, str, bytes]]


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args: object, **kwargs: object) -> None:
        _ = (args, kwargs)


@contextmanager
def _local_server(routes: RouteMap, hits: list[str]) -> Iterator[str]:
    def _app(environ: WSGIEnvironment, start_response: StartResponse) -> Iterable[bytes]:
        path = str(environ.get("PATH_INFO", "/"))
        hits.append(path)
        status, ctype, payload = routes.get(
            path, (HTTPStatus.NOT_FOUND, "text/plain", b"not found")
        )
        headers = [("Content-Type", ctype), ("Content-Length", str(len(payload)))]
        start_response(f"{status.value} {status.phrase}", headers)
        return [payload]

    server: WSGIServer = make_server("127.0.0.1", 0, _app, handler_class=_QuietHandler)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    try:
        yield f"http://127.0.0.1:{int(server.server_address[1])}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def _planned_item(urls: tuple[str, ...]) -> PlannedSourceItem:
    return PlannedSourceItem(
        canonical_id=CanonicalSourceId("doi:10.1000/test-1"),
        rank=1,
        role="primary",
        included=True,
        source_kind="academic_paper",
        title="Offline Hybrid RAG",
        authors=("A. Researcher",),
        publication_year=2025,
        doi="10.1000/test-1",
        isbn=None,
        arxiv_id=None,
        license_label=None,
        download_links=tuple(DownloadLink(url=url, channel="open_link") for url in urls),
        discovered_by_providers=("openalex",),
        language="en",
        language_from_record=True,
        cosine_score=0.9,
        llm_score=None,
        semantic_score=0.9,
        relevance_rationale="test",
    )


def _paywall_html(extra_links: str = "") -> bytes:
    filler = " ".join(f"abstract{i}" for i in range(90))
    return (
        "<!doctype html><html><body><main><h1>Offline Hybrid RAG</h1>"
        f"<p>{filler}</p><p>Buy this article. Access through your institution.</p>"
        f"{extra_links}</main></body></html>"
    ).encode()


def _run_source(
    context: RuntimeContext,
    item: PlannedSourceItem,
    guard: StagingGuard,
    events: list[PipelineEvent],
) -> tuple[str, set[str]]:
    engine = FakeEmbeddingEngine()
    pack_req = PackOpenRequest(
        topic_slug="test-pack",
        canonical_title="Offline Hybrid RAG",
        brief_hash="0" * 64,
        execution_mode="full_auto",
    )
    with open_pack_writer(context, pack_req, engine) as writer:
        setup = SourceRunSetup(
            context=context,
            guard=guard,
            writer=writer,
            engine=engine,
            emitter=EventEmitter(context, events.append),
            settings=BuildSettings(),
            topic_query="Offline Hybrid RAG",
        )
        report = SourceRunner(setup).run(item, 1)
        return report.outcome, set(writer.committed_ids())


def test_conversions_propagate_requested_url_and_build_single_link_target() -> None:
    item = _planned_item(("https://publisher.example/a.pdf",))
    artifact = StagedArtifact(
        canonical_id=item.canonical_id,
        acquisition_channel="open_link",
        requested_url="https://publisher.example/content/pdf/10.1000/a",
        resolved_url="https://publisher.example/chapter/10.1000/a",
        path=Path("staged.html"),
        byte_size=10,
        sha256_hex="a" * 64,
        content_type_header="text/html",
        attempts_used=1,
    )
    req = extraction_request(item, artifact)
    assert req.requested_url == "https://publisher.example/content/pdf/10.1000/a"
    target = single_link_target(item, "https://repo.edu/a.pdf", "open_access_locator")
    assert len(target.links) == 1
    assert target.links[0].url == "https://repo.edu/a.pdf"
    assert target.links[0].channel == "open_access_locator"


def test_link_one_html_stub_falls_back_to_link_two_pdf_with_clean_staging(tmp_path: Path) -> None:
    routes: RouteMap = {
        "/paywall.html": (HTTPStatus.OK, "text/html", _paywall_html()),
        "/open.pdf": (HTTPStatus.OK, "application/pdf", build_text_pdf((HYBRID_PAGE,))),
    }
    hits: list[str] = []
    events: list[PipelineEvent] = []
    with (
        _local_server(routes, hits) as base,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        port = int(base.rsplit(":", 1)[1])
        limits = DownloadLimits(max_bytes=1048576, timeout_seconds=5.0, max_attempts=1)
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
        item = _planned_item((f"{base}/paywall.html", f"{base}/open.pdf"))
        with open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as guard:
            outcome, committed = _run_source(ctx, item, guard, events)
        assert not any(ctx.paths.staging_dir.rglob("*"))
    assert outcome == "committed"
    assert committed == {item.canonical_id}
    assert hits == ["/paywall.html", "/open.pdf"]
    assert max(event.staging_files_active for event in events) <= 1
    assert events[-1].staging_files_active == 0


def test_html_rejection_follows_up_to_two_deduplicated_linked_pdfs(tmp_path: Path) -> None:
    links_html = (
        '<a href="/bad.pdf">Bad</a><a href="/bad.pdf">Bad Dup</a>'
        '<a href="/notes.txt">Notes</a><a href="/good.pdf">Good</a>'
        '<a href="/third.pdf">Third</a>'
    )
    routes: RouteMap = {
        "/stub.html": (HTTPStatus.OK, "text/html", _paywall_html(links_html)),
        "/bad.pdf": (HTTPStatus.NOT_FOUND, "text/plain", b"missing"),
        "/good.pdf": (HTTPStatus.OK, "application/pdf", build_text_pdf((HYBRID_PAGE,))),
        "/third.pdf": (HTTPStatus.OK, "application/pdf", build_text_pdf((HYBRID_PAGE,))),
        "/link2.pdf": (HTTPStatus.OK, "application/pdf", build_text_pdf((HYBRID_PAGE,))),
    }
    hits: list[str] = []
    events: list[PipelineEvent] = []
    with (
        _local_server(routes, hits) as base,
        open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx,
    ):
        port = int(base.rsplit(":", 1)[1])
        limits = DownloadLimits(max_bytes=1048576, timeout_seconds=5.0, max_attempts=1)
        policy = DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,))
        item = _planned_item((f"{base}/stub.html", f"{base}/link2.pdf"))
        with open_staging_guard(ctx, limits, policy, NoExtendedAccess()) as guard:
            outcome, committed = _run_source(ctx, item, guard, events)
        assert not any(ctx.paths.staging_dir.rglob("*"))
    assert outcome == "committed"
    assert committed == {item.canonical_id}
    assert hits == ["/stub.html", "/bad.pdf", "/good.pdf"]
    assert max(event.staging_files_active for event in events) <= 1
    assert events[-1].staging_files_active == 0


class _StubHtmlRejectGuard(StagingGuard):
    def __init__(self, staging_dir: Path) -> None:
        self._dir = staging_dir
        self.link_counts: list[int] = []

    @override
    @contextmanager
    def acquire(self, target: AcquisitionTarget) -> Iterator[StagingOutcome]:
        self.link_counts.append(len(target.links))
        if not target.links:
            yield StagingOutcome(status="unavailable", failure_reason="not configured")
            return
        login_html = b"<!doctype html><html><body><p>Sign in required</p></body></html>"
        self._dir.mkdir(parents=True, exist_ok=True)
        staged = self._dir / "login.pdf"
        staged.write_bytes(login_html)
        artifact = StagedArtifact(
            canonical_id=target.canonical_id,
            acquisition_channel="open_link",
            requested_url=target.links[0].url,
            resolved_url=target.links[0].url,
            path=staged,
            byte_size=len(login_html),
            sha256_hex="b" * 64,
            content_type_header="application/pdf",
            attempts_used=1,
        )
        try:
            yield StagingOutcome(status="staged", artifact=artifact)
        finally:
            staged.unlink(missing_ok=True)


def test_all_open_links_rejected_tries_empty_links_and_keeps_informative_reason(
    tmp_path: Path,
) -> None:
    events: list[PipelineEvent] = []
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        guard = _StubHtmlRejectGuard(ctx.paths.staging_dir)
        item = _planned_item(("https://publisher.example/login.pdf",))
        outcome, _ = _run_source(ctx, item, guard, events)
    assert guard.link_counts == [1, 0]
    assert outcome == "rejected"
    assert events[-1].staging_files_active == 0
