import hashlib
from pathlib import Path
from typing import override

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m10_acquisition_planner.contracts import AcquisitionPlan, DownloadLink, PlannedSourceItem
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    DestinationPolicy,
    ExtendedAccessPort,
    ExtendedFetchResult,
    LocalFileSpec,
)
from m14_knowledge_store.api import open_pack_writer
from m14_knowledge_store.contracts import PackOpenRequest
from m15_pipeline.acquisition import AcquisitionJob, run_acquisition
from m15_pipeline.contracts import BuildSettings, PipelineEvent
from m15_pipeline.conversions import acquisition_target
from m15_pipeline.demo.content import DEMO_THEMES, DEMO_TITLE, standard_sources
from m15_pipeline.demo.pdf import build_text_pdf
from m15_pipeline.demo.server import DemoFile, demo_url, serve_demo_files
from m15_pipeline.events import EventEmitter
from m15_pipeline.selftest.checks_extended import _plan_item
from m15_pipeline.services import AcquisitionServices


class _SpyExtended(ExtendedAccessPort):
    def __init__(self, result: ExtendedFetchResult | None = None) -> None:
        self.calls: list[CanonicalSourceId] = []
        self.targets: list[AcquisitionTarget] = []
        self._result = result or ExtendedFetchResult(status="unavailable", detail="spy unavailable")

    @override
    def find(self, target: AcquisitionTarget) -> ExtendedFetchResult:
        self.calls.append(target.canonical_id)
        self.targets.append(target)
        return self._result


def _pdf_bytes() -> bytes:
    return standard_sources()[0].file_bytes()


def _run_with_links(
    tmp_path: Path,
    links: tuple[DownloadLink, ...],
    port: int,
    spy: _SpyExtended,
) -> tuple[str, int]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as ctx:
        engine = FakeEmbeddingEngine()
        events: list[PipelineEvent] = []
        emitter = EventEmitter(ctx, events.append)
        item: PlannedSourceItem = _plan_item(1, DEMO_TITLE, links)
        plan = AcquisitionPlan(
            plan_version=1,
            topic_slug="spy-extended-test",
            canonical_title=DEMO_TITLE,
            core_themes=DEMO_THEMES,
            source_budget=1,
            reserve_budget=0,
            deduplicated_removed_count=0,
            ranking_mode="embedding_only",
            items=(item,),
        )
        req = PackOpenRequest(
            topic_slug="spy-extended-test",
            canonical_title=DEMO_TITLE,
            brief_hash="spy-extended-hash",
            execution_mode="full_auto",
        )
        services = AcquisitionServices(
            engine=engine,
            extended=spy,
            policy=DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(port,)),
        )
        with open_pack_writer(ctx, req, engine) as writer:
            job = AcquisitionJob(
                plan, writer, services, emitter, BuildSettings(), retry_deferred=False
            )
            summary = run_acquisition(ctx, job)
        assert not any(ctx.paths.staging_dir.rglob("*"))
        return (summary.status, summary.sources_committed)


def test_extended_access_not_called_on_first_link_404_when_second_link_succeeds(
    tmp_path: Path,
) -> None:
    files = {"good.pdf": DemoFile(body=_pdf_bytes(), content_type="application/pdf")}
    with serve_demo_files(files) as port:
        spy = _SpyExtended()
        links = (
            DownloadLink(url=f"http://127.0.0.1:{port}/missing.pdf", channel="open_link"),
            DownloadLink(url=demo_url(port, "good.pdf"), channel="open_link"),
        )
        status, committed = _run_with_links(tmp_path, links, port, spy)
        assert status == "completed"
        assert committed == 1
        assert spy.calls == []


def test_extended_access_called_once_after_all_open_links_fail(tmp_path: Path) -> None:
    files = {"good.pdf": DemoFile(body=_pdf_bytes(), content_type="application/pdf")}
    with serve_demo_files(files) as port:
        spy = _SpyExtended()
        links = (
            DownloadLink(url=f"http://127.0.0.1:{port}/missing1.pdf", channel="open_link"),
            DownloadLink(url=f"http://127.0.0.1:{port}/missing2.pdf", channel="open_link"),
        )
        _run_with_links(tmp_path, links, port, spy)
        assert len(spy.calls) == 1


def test_off_topic_rejection_skips_extended_access(tmp_path: Path) -> None:
    cooking_pdf = build_text_pdf(("Slow cooked tomato sauce with basil pasta recipe. " * 20,))
    files = {"off.pdf": DemoFile(body=cooking_pdf, content_type="application/pdf")}
    with serve_demo_files(files) as port:
        spy = _SpyExtended()
        links = (DownloadLink(url=demo_url(port, "off.pdf"), channel="open_link"),)
        _, committed = _run_with_links(tmp_path, links, port, spy)
        assert committed == 0
        assert spy.calls == []


def test_off_topic_after_paywall_stub_skips_extended_access(tmp_path: Path) -> None:
    cooking_pdf = build_text_pdf(("Slow cooked tomato sauce with basil pasta recipe. " * 20,))
    paywall_html = (
        b"<!doctype html><html><body>"
        b"<p>Buy this article. Access through your institution.</p></body></html>"
    )
    files = {
        "paywall.html": DemoFile(body=paywall_html, content_type="text/html"),
        "off.pdf": DemoFile(body=cooking_pdf, content_type="application/pdf"),
    }
    with serve_demo_files(files) as port:
        spy = _SpyExtended()
        links = (
            DownloadLink(url=demo_url(port, "paywall.html"), channel="open_link"),
            DownloadLink(url=demo_url(port, "off.pdf"), channel="open_link"),
        )
        _, committed = _run_with_links(tmp_path, links, port, spy)
        assert committed == 0
        assert spy.calls == []


def test_acquisition_target_forwards_authors_and_publication_year() -> None:
    item = _plan_item(1, DEMO_TITLE, ()).model_copy(
        update={
            "authors": ("Ada Lovelace", "Alan Turing"),
            "publication_year": 1950,
        }
    )
    target = acquisition_target(item)
    assert target.authors == ("Ada Lovelace", "Alan Turing")
    assert target.publication_year == 1950


def test_extended_access_receives_forwarded_authors_and_publication_year(
    tmp_path: Path,
) -> None:
    files = {"good.pdf": DemoFile(body=_pdf_bytes(), content_type="application/pdf")}
    with serve_demo_files(files) as port:
        spy = _SpyExtended()
        links = (DownloadLink(url=f"http://127.0.0.1:{port}/missing.pdf", channel="open_link"),)
        _run_with_links(tmp_path, links, port, spy)
        assert len(spy.targets) == 1
        assert spy.targets[0].authors == ("M15 Lab",)
        assert spy.targets[0].publication_year == 2026


def test_local_file_extended_fallback_commits_and_preserves_incoming(tmp_path: Path) -> None:
    payload = _pdf_bytes()
    incoming = tmp_path / "var" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    cached_pdf = incoming / "fallback.pdf"
    cached_pdf.write_bytes(payload)
    spec = LocalFileSpec(
        path=cached_pdf,
        ext=".pdf",
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        source_uri="tg://docs_bot/msg/99",
    )
    spy = _SpyExtended(ExtendedFetchResult(status="local_file", local_file=spec, detail="cached"))
    files = {"unused.pdf": DemoFile(body=payload, content_type="application/pdf")}
    with serve_demo_files(files) as port:
        links = (DownloadLink(url=f"http://127.0.0.1:{port}/missing.pdf", channel="open_link"),)
        status, committed = _run_with_links(tmp_path, links, port, spy)
        assert status == "completed"
        assert committed == 1
        assert len(spy.targets) == 1
        assert spy.targets[0].authors == ("M15 Lab",)
        assert spy.targets[0].publication_year == 2026
    assert cached_pdf.is_file()
    assert cached_pdf.read_bytes() == payload
