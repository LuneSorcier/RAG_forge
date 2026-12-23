import json
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import cast

import pytest

ALL_33: tuple[str, ...] = (
    "en",
    "zh",
    "ru",
    "de",
    "fr",
    "es",
    "pt",
    "hi",
    "bn",
    "ar",
    "ja",
    "ko",
    "pl",
    "tr",
    "el",
    "it",
    "nl",
    "la",
    "ur",
    "ta",
    "mr",
    "id",
    "vi",
    "th",
    "tl",
    "sw",
    "yo",
    "am",
    "ha",
    "uk",
    "ro",
    "hu",
    "uz",
)
CORE_SIX: tuple[str, ...] = ("en", "pt", "es", "fr", "de", "nl")


class _DomBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.root: dict[str, object] = {"tag": "root", "attrs": {}, "children": [], "text": ""}
        self._stack: list[dict[str, object]] = [self.root]
        self._void: frozenset[str] = frozenset({"meta", "link", "input", "br", "hr"})

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node: dict[str, object] = {
            "tag": tag,
            "attrs": {key: val or "" for key, val in attrs},
            "children": [],
            "text": "",
        }
        cast("list[dict[str, object]]", self._stack[-1]["children"]).append(node)
        if tag not in self._void:
            self._stack.append(node)

    def handle_data(self, data: str) -> None:
        if data.strip():
            current = self._stack[-1]
            prior = cast("str", current["text"])
            current["text"] = f"{prior} {data.strip()}".strip() if prior else data.strip()

    def handle_endtag(self, tag: str) -> None:
        if len(self._stack) > 1 and self._stack[-1]["tag"] == tag:
            self._stack.pop()


def _run_ui(
    defaults: dict[str, object],
    events: list[dict[str, object]] | None = None,
    *,
    reset_after: bool = False,
) -> dict[str, object]:
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node runtime unavailable")
    static_root = Path(__file__).resolve().parents[1] / "src" / "m17_web_ui" / "static"
    harness_path = Path(__file__).resolve().parent / "fixtures" / "node_dom_harness.txt"
    builder = _DomBuilder()
    builder.feed((static_root / "index.html").read_text(encoding="utf-8"))
    payload = {
        "dom": builder.root,
        "apiJs": (static_root / "api.js").read_text(encoding="utf-8"),
        "viewsJs": (static_root / "build_views.js").read_text(encoding="utf-8"),
        "buildJs": (static_root / "build.js").read_text(encoding="utf-8"),
        "defaults": defaults,
        "events": events or [],
        "resetAfter": reset_after,
    }
    harness = harness_path.read_text(encoding="utf-8")
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", harness],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    return cast("dict[str, object]", json.loads(proc.stdout))


def _default_payload(selected: tuple[str, ...] = CORE_SIX) -> dict[str, object]:
    return {
        "search_languages": list(ALL_33),
        "default_selected_languages": list(selected),
        "depth_profile": "standard",
        "execution_mode": "full_auto",
    }


def _finish_event(ranking_mode: str, diags: list[dict[str, object]]) -> dict[str, object]:
    return {
        "kind": "run_finished",
        "staging_files_active": 0,
        "summary": {
            "status": "completed",
            "sources_committed": 1,
            "sources_planned": 2,
            "sources_deferred_human": 0,
            "failure_message": None,
            "ranking_mode": ranking_mode,
            "provider_diagnostics": diags,
        },
    }


def test_initial_load_ticks_only_defaults_and_falls_back_to_first_six() -> None:
    configured = cast("dict[str, object]", _run_ui(_default_payload(CORE_SIX))["initial"])
    assert configured["total"] == 33
    checked = cast("list[str]", configured["checked"])
    assert set(checked) == set(CORE_SIX)
    assert len(checked) == 6
    assert configured["warningHidden"] is True
    fallback = cast("dict[str, object]", _run_ui(_default_payload(()))["initial"])
    assert fallback["total"] == 33
    assert fallback["checked"] == list(ALL_33[:6])
    assert fallback["warningHidden"] is True


def test_language_presets_and_over_ten_warning_toggle() -> None:
    res = _run_ui(_default_payload(CORE_SIX))
    presets = cast("dict[str, dict[str, object]]", res["presets"])
    assert presets["Core 6"] == {"count": 6, "warningHidden": True}
    assert cast("int", presets["Western/Academic"]["count"]) <= 10
    assert presets["Western/Academic"]["warningHidden"] is True
    assert presets["Global 12"] == {"count": 12, "warningHidden": False}
    assert presets["All 33"] == {"count": 33, "warningHidden": False}
    manual = cast("list[dict[str, object]]", res["manual"])
    assert manual == [{"count": 10, "warningHidden": True}, {"count": 11, "warningHidden": False}]


def _degraded_events(degraded_mode: str) -> list[dict[str, object]]:
    diags: list[dict[str, object]] = [
        {"provider_name": "openalex", "status": "ok", "candidate_count": 12},
        {"provider_name": "wikipedia", "status": "error", "candidate_count": 0},
        {"provider_name": "semantic_scholar", "status": "rate_limited", "candidate_count": 0},
    ]
    return [
        {"kind": "warning_raised", "staging_files_active": 0, "message": "Ranking degraded."},
        {
            "kind": "source_finished",
            "staging_files_active": 1,
            "number": 1,
            "title": "Good",
            "outcome": "committed",
            "reason_code": None,
        },
        {
            "kind": "source_finished",
            "staging_files_active": 0,
            "number": 2,
            "title": "Off Topic",
            "outcome": "rejected",
            "reason_code": "REJECTED_OFF_TOPIC",
        },
        _finish_event(degraded_mode, diags),
    ]


@pytest.mark.parametrize("degraded_mode", ["embedding_only", "hybrid_partial"])
def test_build_health_banner_degraded_providers_and_reason_codes(degraded_mode: str) -> None:
    res = _run_ui(_default_payload(), events=_degraded_events(degraded_mode), reset_after=True)
    rows = cast("list[dict[str, str]]", res["rows"])
    assert "REJECTED_OFF_TOPIC" in rows[1]["text"]
    assert rows[1]["className"] == "failed"
    assert "null" not in rows[0]["text"].lower()
    health = cast("dict[str, object]", res["health"])
    assert health["hidden"] is False
    assert "health-degraded" in cast("str", health["className"])
    assert degraded_mode in cast("str", health["rankingText"])
    assert "openalex" in cast("str", health["providersText"])
    assert "12" in cast("str", health["providersText"])
    assert health["pills"] == ["error", "rate_limited"]
    assert "Ranking degraded." in cast("str", health["warningsText"])
    assert res["afterResetHidden"] is True


def test_build_health_banner_healthy_mode_omits_degraded_styling() -> None:
    events = [
        _finish_event(
            "embedding_plus_llm",
            [{"provider_name": "openalex", "status": "ok", "candidate_count": 8}],
        )
    ]
    res = _run_ui(_default_payload(), events=events)
    health = cast("dict[str, object]", res["health"])
    assert health["hidden"] is False
    assert "health-degraded" not in cast("str", health["className"])
    assert "embedding_plus_llm" in cast("str", health["rankingText"])
    assert health["pills"] == []


def test_custom_subset_defaults_keep_core_six_preset_and_failed_reasons() -> None:
    events: list[dict[str, object]] = [
        {
            "kind": "source_finished",
            "staging_files_active": 0,
            "number": 1,
            "title": "Broken PDF",
            "outcome": "failed",
            "reason_code": "download_error",
        },
        _finish_event(
            "embedding_plus_llm",
            [
                {"provider_name": "doaj", "status": "timeout", "candidate_count": 0},
                {"provider_name": "core", "status": "skipped_unconfigured", "candidate_count": 0},
            ],
        ),
    ]
    res = _run_ui(_default_payload(("en", "de")), events=events)
    initial = cast("dict[str, object]", res["initial"])
    assert initial["checked"] == ["en", "de"]
    presets = cast("dict[str, dict[str, object]]", res["presets"])
    assert presets["Core 6"] == {"count": 6, "warningHidden": True}
    rows = cast("list[dict[str, str]]", res["rows"])
    assert "download_error" in rows[0]["text"]
    assert rows[0]["className"] == "failed"
    health = cast("dict[str, object]", res["health"])
    assert "health-warn" in cast("str", health["className"])
    assert health["pills"] == ["timeout", "skipped_unconfigured"]
