import asyncio
from pathlib import Path

import pytest
from mcp.types import CallToolResult, TextContent

from m02_runtime.api import open_runtime
from m02_runtime.contracts import CanonicalSourceId, JsonValue, RuntimeOpenRequest
from m14_knowledge_store.api import default_engine_factory, open_pack_reader, write_sample_pack
from m18_mcp_server.api import create_server
from m18_mcp_server.contracts import (
    EXPECTED_TOOL_NAMES,
    INVALID_TOPIC_MESSAGE,
    McpToolResult,
)


def _parse_result(call_result: CallToolResult) -> McpToolResult:
    text_blocks = [block.text for block in call_result.content if isinstance(block, TextContent)]
    assert text_blocks
    return McpToolResult.model_validate_json(text_blocks[0])


def _call_parsed(
    tmp_path: Path,
    tool_name: str,
    arguments: dict[str, JsonValue],
) -> tuple[McpToolResult, CallToolResult]:
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        server = create_server(context)
        raw = asyncio.run(server.call_tool(tool_name, arguments))
    assert isinstance(raw, CallToolResult)
    return (_parse_result(raw), raw)


def test_server_offers_four_read_only_tools(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        server = create_server(context)
        tools = asyncio.run(server.list_tools())
    assert tuple(tool.name for tool in tools) == EXPECTED_TOOL_NAMES
    for tool in tools:
        assert tool.description
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True


def test_list_knowledge_packs_returns_sample_pack(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    empty_parsed, _ = _call_parsed(tmp_path, "list_knowledge_packs", {})
    assert empty_parsed.ok is True
    assert empty_parsed.untrusted_content is False
    assert empty_parsed.data == []

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
    filled_parsed, _ = _call_parsed(tmp_path, "list_knowledge_packs", {})
    assert filled_parsed.ok is True
    assert filled_parsed.data == [
        {
            "topic_slug": "sample-pack",
            "source_count": 3,
            "chunk_count": 27,
            "embedding_model": "fake-word-hash-384",
        }
    ]


def test_search_knowledge_pack_returns_three_untrusted_hits(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
    parsed, raw = _call_parsed(
        tmp_path,
        "search_knowledge_pack",
        {"topic_slug": "sample-pack", "query": "hybrid search", "top_k": 3},
    )
    assert parsed.ok is True
    assert parsed.untrusted_content is True
    assert raw.structured_content is not None
    assert raw.structured_content["untrusted_content"] is True
    assert isinstance(parsed.data, dict)
    assert "untrusted_content_notice" in parsed.data
    hits = parsed.data["hits"]
    assert isinstance(hits, list)
    assert len(hits) == 3
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["source_title"] == "Sample Source B"
        assert isinstance(hit["page_start"], int)
        assert hit["page_start"] >= 1
        assert isinstance(hit["score"], float)
        assert hit["score"] > 0


def test_get_source_document_returns_full_markdown_and_handles_missing(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
        reader = open_pack_reader(context, "sample-pack", default_engine_factory(context))
        expected_md = reader.get_source_markdown(CanonicalSourceId("url:samplea000000000"))
    assert expected_md is not None
    parsed, _ = _call_parsed(
        tmp_path,
        "get_source_document",
        {"topic_slug": "sample-pack", "canonical_id": "url:samplea000000000"},
    )
    assert parsed.ok is True
    assert parsed.untrusted_content is True
    assert isinstance(parsed.data, dict)
    assert parsed.data["markdown"] == expected_md

    missing, _ = _call_parsed(
        tmp_path,
        "get_source_document",
        {"topic_slug": "sample-pack", "canonical_id": "url:doesnotexist"},
    )
    assert missing.ok is False
    assert missing.untrusted_content is False
    assert missing.data is None
    assert missing.error_message is not None
    assert "source not found" in missing.error_message


def test_get_provenance_manifest_lists_committed_and_rejected(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
    parsed, _ = _call_parsed(tmp_path, "get_provenance_manifest", {"topic_slug": "sample-pack"})
    assert parsed.ok is True
    assert parsed.untrusted_content is False
    assert isinstance(parsed.data, dict)
    counts = parsed.data["counts"]
    assert isinstance(counts, dict)
    assert counts["committed"] == 3
    assert counts["rejected"] == 1
    sources = parsed.data["sources"]
    assert isinstance(sources, list)
    assert len(sources) == 4


@pytest.mark.parametrize(
    "bad_slug",
    ["../secrets", "..\\secrets", "", "UPPER", "sub/pack", "a" * 81],
)
def test_invalid_slug_refused_across_all_pack_tools(tmp_path: Path, bad_slug: str) -> None:
    (tmp_path / "config").mkdir()
    calls: tuple[tuple[str, dict[str, JsonValue]], ...] = (
        ("search_knowledge_pack", {"topic_slug": bad_slug, "query": "test"}),
        (
            "get_source_document",
            {"topic_slug": bad_slug, "canonical_id": "url:samplea000000000"},
        ),
        ("get_provenance_manifest", {"topic_slug": bad_slug}),
    )
    for tool_name, arguments in calls:
        parsed, _ = _call_parsed(tmp_path, tool_name, arguments)
        assert parsed.ok is False
        assert parsed.untrusted_content is False
        assert parsed.data is None
        assert parsed.error_message == INVALID_TOPIC_MESSAGE


def test_symlink_escape_refused_with_invalid_topic_name(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    kb_dir = tmp_path / "knowledge-bases"
    kb_dir.mkdir(parents=True)
    outside = tmp_path / "outside-secrets"
    outside.mkdir()
    link_path = kb_dir / "escape-link"
    try:
        link_path.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this host")
    parsed, _ = _call_parsed(
        tmp_path,
        "get_provenance_manifest",
        {"topic_slug": "escape-link"},
    )
    assert parsed.ok is False
    assert parsed.error_message == INVALID_TOPIC_MESSAGE


def test_tool_failures_return_ok_false_and_log_m18_events(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    missing, _ = _call_parsed(tmp_path, "get_provenance_manifest", {"topic_slug": "no-such-pack"})
    assert missing.ok is False
    assert missing.data is None
    assert missing.error_message

    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="mcp")) as context:
        write_sample_pack(context, "sample-pack")
    bad_top_k, _ = _call_parsed(
        tmp_path,
        "search_knowledge_pack",
        {"topic_slug": "sample-pack", "query": "hybrid", "top_k": 0},
    )
    assert bad_top_k.ok is False
    assert bad_top_k.data is None
    assert bad_top_k.error_message

    corrupt_dir = tmp_path / "knowledge-bases" / "corrupt-pack"
    corrupt_dir.mkdir(parents=True)
    (corrupt_dir / "index.sqlite").write_bytes(b"not a sqlite database")
    corrupt, _ = _call_parsed(tmp_path, "get_provenance_manifest", {"topic_slug": "corrupt-pack"})
    assert corrupt.ok is False
    assert corrupt.data is None
    assert corrupt.error_message

    log_files = list((tmp_path / "app-runtime-logs").rglob("*.jsonl"))
    assert log_files
    combined = "\n".join(path.read_text(encoding="utf-8") for path in log_files)
    assert '"M18"' in combined
    assert "mcp_tool_failed" in combined
