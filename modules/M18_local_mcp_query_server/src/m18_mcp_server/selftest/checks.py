from pathlib import Path

from pydantic import ValidationError

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import CanonicalSourceId, ConfigInvalid
from m14_knowledge_store.api import default_engine_factory, open_pack_reader, write_sample_pack
from m18_mcp_server.contracts import EXPECTED_TOOL_NAMES, INVALID_TOPIC_MESSAGE
from m18_mcp_server.selftest.client_probe import (
    SelfTestCheck,
    SessionTranscript,
    installed_mcp_executable,
    probe_mcp_config_boot,
    probe_raw_wire_purity,
    run_live_session_transcript,
)

SENTENCE_TOOLS: str = "The server started and offered 4 tools"
SENTENCE_SEARCH: str = (
    "The search tool returned 3 results from the sample pack, each with title, page and score"
)
SENTENCE_DOCUMENT: str = "The document tool returned the full text of Sample Source A"
SENTENCE_MANIFEST: str = "The manifest tool listed 3 saved sources and 1 rejected source"
SENTENCE_SLUG: str = 'The topic name "../secrets" was refused with "invalid topic name"'
SENTENCE_WIRE: str = (
    "Nothing except the server's replies was sent over its connection to the AI app"
)
SENTENCE_CONFIG: str = (
    "The setup command printed by mcp-config starts the server, and it offers 4 tools"
)
SENTENCE_UNTRUSTED: str = "Search results are marked as untrusted text for the AI app"


def _check_tools(transcript: SessionTranscript) -> SelfTestCheck:
    passed = transcript.tool_names == EXPECTED_TOOL_NAMES
    return SelfTestCheck(
        sentence=SENTENCE_TOOLS,
        passed=passed,
        expected=str(list(EXPECTED_TOOL_NAMES)),
        actual=str(list(transcript.tool_names)),
    )


def _check_search(transcript: SessionTranscript) -> SelfTestCheck:
    res = transcript.search_result
    hits = res.data.get("hits") if isinstance(res.data, dict) else None
    valid_hits = (
        isinstance(hits, list)
        and len(hits) == 3
        and all(
            isinstance(item, dict)
            and bool(item.get("source_title"))
            and isinstance(item.get("page_start"), int)
            and isinstance(item.get("score"), float)
            for item in hits
        )
    )
    passed = res.ok and valid_hits
    count = len(hits) if isinstance(hits, list) else 0
    return SelfTestCheck(
        sentence=SENTENCE_SEARCH,
        passed=passed,
        expected="ok=True with 3 hits having title, page_start, score",
        actual=f"ok={res.ok}, hits={count}",
    )


def _check_document(transcript: SessionTranscript, expected_md: str) -> SelfTestCheck:
    res = transcript.document_result
    markdown = res.data.get("markdown") if isinstance(res.data, dict) else None
    passed = (
        res.ok
        and res.untrusted_content is True
        and isinstance(markdown, str)
        and markdown == expected_md
        and "# Sample Source A" in markdown
    )
    return SelfTestCheck(
        sentence=SENTENCE_DOCUMENT,
        passed=passed,
        expected="full Sample Source A markdown",
        actual=f"ok={res.ok}, len={len(markdown) if isinstance(markdown, str) else 0}",
    )


def _check_manifest(transcript: SessionTranscript) -> SelfTestCheck:
    res = transcript.manifest_result
    counts = res.data.get("counts") if isinstance(res.data, dict) else None
    committed = counts.get("committed") if isinstance(counts, dict) else None
    rejected = counts.get("rejected") if isinstance(counts, dict) else None
    passed = res.ok and committed == 3 and rejected == 1
    return SelfTestCheck(
        sentence=SENTENCE_MANIFEST,
        passed=passed,
        expected="committed=3, rejected=1",
        actual=f"committed={committed}, rejected={rejected}",
    )


def _check_invalid_slug(transcript: SessionTranscript) -> SelfTestCheck:
    res = transcript.invalid_slug_result
    passed = res.ok is False and res.error_message == INVALID_TOPIC_MESSAGE
    return SelfTestCheck(
        sentence=SENTENCE_SLUG,
        passed=passed,
        expected=f"ok=False, error_message={INVALID_TOPIC_MESSAGE!r}",
        actual=f"ok={res.ok}, error_message={res.error_message!r}",
    )


def _check_untrusted(transcript: SessionTranscript) -> SelfTestCheck:
    res = transcript.search_result
    passed = res.untrusted_content is True and transcript.search_structured_untrusted
    return SelfTestCheck(
        sentence=SENTENCE_UNTRUSTED,
        passed=passed,
        expected="untrusted_content=True",
        actual=f"text={res.untrusted_content}, structured={transcript.search_structured_untrusted}",
    )


def _fail_all_with_error(error: Exception) -> list[SelfTestCheck]:
    sentences = (
        SENTENCE_TOOLS,
        SENTENCE_SEARCH,
        SENTENCE_DOCUMENT,
        SENTENCE_MANIFEST,
        SENTENCE_SLUG,
        SENTENCE_WIRE,
        SENTENCE_CONFIG,
        SENTENCE_UNTRUSTED,
    )
    detail = f"{type(error).__name__}: {error}"
    return [
        SelfTestCheck(sentence=sentence, passed=False, expected="pass", actual=detail)
        for sentence in sentences
    ]


def _assemble_checks(
    transcript: SessionTranscript,
    expected_md: str,
    wire_result: tuple[bool, str],
    config_result: tuple[bool, str],
) -> list[SelfTestCheck]:
    wire_ok, wire_actual = wire_result
    cfg_ok, cfg_actual = config_result
    return [
        _check_tools(transcript),
        _check_search(transcript),
        _check_document(transcript, expected_md),
        _check_manifest(transcript),
        _check_invalid_slug(transcript),
        SelfTestCheck(
            sentence=SENTENCE_WIRE,
            passed=wire_ok,
            expected="only JSON-RPC replies on stdout",
            actual=wire_actual,
        ),
        SelfTestCheck(
            sentence=SENTENCE_CONFIG,
            passed=cfg_ok,
            expected=str(list(EXPECTED_TOOL_NAMES)),
            actual=cfg_actual,
        ),
        _check_untrusted(transcript),
    ]


def run_all_checks(context: RuntimeContext, cache_root: Path | None) -> list[SelfTestCheck]:
    try:
        write_sample_pack(context, "sample-pack")
        reader = open_pack_reader(context, "sample-pack", default_engine_factory(context))
        expected_md = reader.get_source_markdown(CanonicalSourceId("url:samplea000000000")) or ""
        mcp_exe = installed_mcp_executable()
        transcript = run_live_session_transcript(mcp_exe, context.paths.repo_root)
        wire_result = probe_raw_wire_purity(mcp_exe, context.paths.repo_root)
        real_root = cache_root.resolve().parent if cache_root is not None else Path.cwd().resolve()
        cfg_result = probe_mcp_config_boot(mcp_exe, real_root)
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        TimeoutError,
        ConfigInvalid,
        ValidationError,
    ) as error:
        return _fail_all_with_error(error)
    return _assemble_checks(transcript, expected_md, wire_result, cfg_result)
