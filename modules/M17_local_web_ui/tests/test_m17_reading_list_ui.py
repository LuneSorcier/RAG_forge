import json
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import cast

import pytest

STATIC_ROOT: str = "src/m17_web_ui/static"
WORLDCAT_LINK: str = "https://search.worldcat.org/isbn/9781949183009"
LIST_PATH: str = "/api/packs/sociocracy/reading-list"
IMPORT_PATH: str = "/api/packs/sociocracy/import"


class _FlatDom(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.nodes: list[dict[str, object]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        named = {key: value or "" for key, value in attrs}
        self.nodes.append({"tag": tag, "attrs": named, "children": [], "text": ""})


def _static_text(name: str) -> str:
    module_dir = Path(__file__).resolve().parents[1]
    return (module_dir / STATIC_ROOT / name).read_text(encoding="utf-8")


def _entry(status: str, *, title: str = "Many Voices One Song") -> dict[str, object]:
    return {
        "canonical_id": f"isbn:{title}",
        "title": title,
        "authors": ["Ted J. Rau", "Jerry Koch-Gonzalez"],
        "publication_year": 2018,
        "source_kind": "book",
        "isbn": "9781949183009",
        "doi": None,
        "rationale": "Seminal handbook",
        "status": status,
        "lookup_links": [WORLDCAT_LINK, "javascript:alert(1)"],
    }


def _reply(status: int, data: object) -> dict[str, object]:
    return {"status": status, "data": data}


def _view(*entries: dict[str, object]) -> dict[str, object]:
    return _reply(200, {"topic_slug": "sociocracy", "entries": list(entries)})


def _finished(status: str) -> dict[str, object]:
    summary = {
        "status": status,
        "topic_slug": "sociocracy",
        "sources_committed": 0,
        "sources_planned": 0,
        "sources_deferred_human": 0,
        "failure_message": None,
        "ranking_mode": "hybrid",
        "provider_diagnostics": [],
    }
    return {"kind": "run_finished", "staging_files_active": 0, "summary": summary}


def _run_ui(
    list_replies: list[dict[str, object]],
    import_reply: dict[str, object] | None = None,
    events: tuple[dict[str, object], ...] = (),
) -> dict[str, object]:
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node runtime unavailable")
    parser = _FlatDom()
    parser.feed(_static_text("index.html"))
    pack = {"topic_slug": "sociocracy", "canonical_title": "Sociocracy", "source_count": 1}
    replies: dict[str, object] = {
        "GET /api/packs": [_reply(200, {"packs": [pack]})],
        f"GET {LIST_PATH}": list_replies,
        f"POST {IMPORT_PATH}": [import_reply or _reply(200, {"status": "completed"})],
    }
    payload = {
        "dom": {"tag": "root", "attrs": {}, "children": parser.nodes, "text": ""},
        "apiJs": _static_text("api.js"),
        "viewsJs": _static_text("build_views.js"),
        "buildJs": _static_text("build.js"),
        "defaults": {"search_languages": ["en"], "depth_profile": "quick"},
        "events": list(events),
        "replies": replies,
    }
    harness = Path(__file__).resolve().parent / "fixtures" / "node_dom_harness.txt"
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", harness.read_text(encoding="utf-8")],
        input=json.dumps(payload),
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    return cast("dict[str, object]", json.loads(proc.stdout))


def _snapshots(result: dict[str, object]) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", result["reading"])


def _entries(snapshot: dict[str, object]) -> list[dict[str, object]]:
    return cast("list[dict[str, object]]", snapshot["entries"])


def test_reading_list_shows_status_rationale_links_and_upload() -> None:
    needed = _entry("cataloged_full_text_needed")
    indexed = _entry("full_text_indexed", title="We the People")
    before, opened, *_ = _snapshots(_run_ui([_view(needed, indexed)]))
    assert before["hidden"] is True
    assert opened["hidden"] is False
    assert "1 of 2" in cast("str", opened["summary"])
    first, second = _entries(opened)
    first_text = cast("str", first["text"])
    assert "Cataloged — Full-text needed" in first_text
    assert "Seminal handbook" in first_text
    assert "Ted J. Rau, Jerry Koch-Gonzalez" in first_text
    assert first["badges"] == ["reading-badge reading-needed"]
    assert first["links"] == [
        {"href": WORLDCAT_LINK, "rel": "noopener noreferrer", "target": "_blank"}
    ]
    assert first["uploads"] == [".pdf,.epub,.md,.txt"]
    assert first["buttons"] == ["Attach Local PDF/EPUB"]
    assert "Full-text indexed" in cast("str", second["text"])
    assert second["badges"] == ["reading-badge reading-indexed"]
    assert second["uploads"] == []
    assert second["buttons"] == []


def test_attaching_a_file_uploads_it_and_refreshes_the_entry() -> None:
    result = _run_ui(
        [_view(_entry("cataloged_full_text_needed")), _view(_entry("full_text_indexed"))]
    )
    _, _, without_file, attached = _snapshots(result)
    assert "Choose a file first" in cast("str", _entries(without_file)[0]["text"])
    requests = cast("list[dict[str, str | None]]", result["requests"])
    uploads = [item for item in requests if item["method"] == "POST"]
    assert len(uploads) == 1
    path = cast("str", uploads[0]["path"])
    assert path.startswith(f"{IMPORT_PATH}?")
    assert "filename=My+Copy.pdf" in path
    assert "canonical_id=isbn%3AMany+Voices+One+Song" in path
    assert uploads[0]["bodyName"] == "My Copy.pdf"
    assert _entries(attached)[0]["badges"] == ["reading-badge reading-indexed"]


def test_a_refused_file_shows_the_reason_and_keeps_the_entry() -> None:
    refused = _reply(422, {"detail": "The file could not be read"})
    snapshots = _snapshots(_run_ui([_view(_entry("cataloged_full_text_needed"))], refused))
    entry = _entries(snapshots[-1])[0]
    assert "The file could not be read" in cast("str", entry["text"])
    assert entry["badges"] == ["reading-badge reading-needed"]


def test_empty_and_unreadable_lists_say_so() -> None:
    empty = _snapshots(_run_ui([_view()]))[1]
    assert empty["hidden"] is False
    assert "No canonical sources" in cast("str", empty["summary"])
    broken = _snapshots(_run_ui([_reply(404, {"detail": "No knowledge pack named x"})]))[1]
    assert broken["hidden"] is False
    assert "No knowledge pack named x" in cast("str", broken["summary"])


def test_a_malformed_link_is_left_out_and_the_list_still_renders() -> None:
    entry = _entry("cataloged_full_text_needed")
    entry["lookup_links"] = ["https://[::1", WORLDCAT_LINK]
    opened = _snapshots(_run_ui([_view(entry, _entry("full_text_indexed"))]))[1]
    assert opened["hidden"] is False
    first, second = _entries(opened)
    assert [link["href"] for link in cast("list[dict[str, object]]", first["links"])] == [
        WORLDCAT_LINK
    ]
    assert second["badges"] == ["reading-badge reading-indexed"]


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_a_build_that_made_no_pack_opens_no_error_panel(status: str) -> None:
    missing = _reply(404, {"detail": "No knowledge pack named x"})
    finished, clicked, *_ = _snapshots(_run_ui([missing], events=(_finished(status),)))
    assert finished["hidden"] is True
    assert clicked["hidden"] is False
    assert "No knowledge pack named x" in cast("str", clicked["summary"])


def test_a_finished_build_opens_its_reading_list() -> None:
    view = _view(_entry("cataloged_full_text_needed"))
    finished = _snapshots(_run_ui([view], events=(_finished("completed"),)))[0]
    assert finished["hidden"] is False
    assert len(_entries(finished)) == 1


def test_page_has_a_labelled_reading_list_section_and_styles() -> None:
    page = _static_text("index.html")
    assert "Canonical Reading List" in page
    assert 'id="reading-list-panel"' in page
    styles = _static_text("style.css")
    assert ".reading-indexed" in styles
    assert ".reading-needed" in styles
