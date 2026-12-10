import base64
import socketserver
import threading
from pathlib import Path
from typing import override

from pydantic import SecretStr

from m02_runtime.api import write_secret, write_section
from m06_harvest_core.api import build_http_client, run_harvest
from m06_harvest_core.contracts import DiscoveredCandidate, FixtureMode
from m09_community_web.backends_ddgs import FixtureDdgsClient
from m09_community_web.backends_http import EXA_SEARCH_URL, TAVILY_SEARCH_URL
from m09_community_web.contracts import WebProviderSettings
from m09_community_web.fixtures_spec import (
    DDGS_FIXTURE_DIR,
    DDGS_RESULT_COUNT,
    SEARXNG_SELFTEST_URL,
    WEB_DOCUMENT_FIXTURE_DIR,
    WEB_QUOTA_FIXTURE_DIR,
    web_default_query,
    web_document_search_query,
    web_quota_fallback_query,
)
from m09_community_web.providers_web_search import WEB_SEARCH_PROVIDER_NAME
from m09_community_web.selftest.checks_community import (
    SelfTestCheck,
    SelfTestLab,
    find_provider,
)
from m09_community_web.selftest.spy_http import SpyHttpClient

DDGS_DEFAULT_SENTENCE: str = (
    "With the default settings and no key set, Web Search uses the free ddgs search: "
    "10 of 10 recorded results read as web pages"
)
QUOTA_FALLBACK_SENTENCE: str = (
    "When the first search service says its free quota is used up, the next one answers the "
    "same search, and the first is not asked again"
)
DOCUMENT_SEARCH_SENTENCE: str = (
    'The document search ("filetype:pdf") goes only to services that understand it, '
    "and a PDF result keeps its file link"
)
WEB_SKIP_SENTENCE: str = (
    "With every search service removed from the settings, Web Search is skipped as not configured"
)
SECRET_LEAK_SENTENCE: str = "The test search keys appear in no recording and no log line"
LOOPBACK_JSON_BODY: bytes = b'{"items":[],"results":[],"quota_remaining":100}'
HEADER_END_LINES: frozenset[bytes] = frozenset({b"\r\n", b"\n", b""})


def _is_valid_web_page(candidate: DiscoveredCandidate, language: str) -> bool:
    return (
        candidate.provider_name == WEB_SEARCH_PROVIDER_NAME
        and candidate.source_kind == "web_page"
        and bool(candidate.title.strip())
        and candidate.landing_url.startswith(("http://", "https://"))
        and candidate.open_download_urls == (candidate.landing_url,)
        and candidate.language == language
    )


def _clear_web_keys(lab: SelfTestLab) -> None:
    write_secret(lab.context, "RAG_FORGE_TAVILY_API_KEY", SecretStr(""))
    write_secret(lab.context, "RAG_FORGE_EXA_API_KEY", SecretStr(""))


def check_web_default_ddgs(lab: SelfTestLab) -> SelfTestCheck:
    _clear_web_keys(lab)
    write_section(lab.context, "providers.web", WebProviderSettings())
    ddgs_replay = FixtureDdgsClient(lab.fixtures_dir / DDGS_FIXTURE_DIR, mode="replay")
    provider = find_provider(lab.context, WEB_SEARCH_PROVIDER_NAME, ddgs_client=ddgs_replay)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / DDGS_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, web_default_query(), (provider,), spy_http)
    status = batch.provider_statuses[0].status
    valid = sum(1 for item in batch.candidates if _is_valid_web_page(item, "en"))
    passed = (
        status == "ok"
        and not spy_http.calls
        and len(batch.candidates) == DDGS_RESULT_COUNT
        and valid == DDGS_RESULT_COUNT
    )
    return SelfTestCheck(
        sentence=DDGS_DEFAULT_SENTENCE,
        passed=passed,
        expected=f"status=ok, 0 HTTP calls, {DDGS_RESULT_COUNT}/{DDGS_RESULT_COUNT} web pages",
        actual=(
            f"status={status}, http_calls={len(spy_http.calls)}, {valid}/{len(batch.candidates)}"
        ),
    )


def check_web_quota_fallback(lab: SelfTestLab) -> SelfTestCheck:
    write_secret(lab.context, "RAG_FORGE_TAVILY_API_KEY", SecretStr(lab.secrets.tavily_api_key))
    write_secret(lab.context, "RAG_FORGE_EXA_API_KEY", SecretStr(lab.secrets.exa_api_key))
    settings = WebProviderSettings(backends=("tavily", "exa"), document_query_variants=False)
    write_section(lab.context, "providers.web", settings)
    provider = find_provider(lab.context, WEB_SEARCH_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / WEB_QUOTA_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, web_quota_fallback_query(), (provider,), spy_http)
    tavily_calls = [call for call in spy_http.calls if call.url == TAVILY_SEARCH_URL]
    exa_calls = [call for call in spy_http.calls if call.url == EXA_SEARCH_URL]
    status = batch.provider_statuses[0].status
    passed = (
        status == "ok"
        and len(tavily_calls) == 1
        and len(exa_calls) == 2
        and len(batch.candidates) >= 2
    )
    return SelfTestCheck(
        sentence=QUOTA_FALLBACK_SENTENCE,
        passed=passed,
        expected="status=ok, tavily_calls=1, exa_calls=2",
        actual=(
            f"status={status}, tavily_calls={len(tavily_calls)}, "
            f"exa_calls={len(exa_calls)}, candidates={len(batch.candidates)}"
        ),
    )


def _extract_document_queries(spy_http: SpyHttpClient) -> tuple[list[str], list[str]]:
    tavily_queries = [
        str((call.json_body or {}).get("query", ""))
        for call in spy_http.calls
        if call.url == TAVILY_SEARCH_URL
    ]
    searxng_queries = [
        call.params.get("q", "")
        for call in spy_http.calls
        if call.url.startswith(SEARXNG_SELFTEST_URL)
    ]
    return (tavily_queries, searxng_queries)


def check_web_document_search(lab: SelfTestLab) -> SelfTestCheck:
    write_secret(lab.context, "RAG_FORGE_TAVILY_API_KEY", SecretStr(lab.secrets.tavily_api_key))
    settings = WebProviderSettings(
        backends=("tavily", "searxng"),
        searxng_url=SEARXNG_SELFTEST_URL,
        document_query_variants=True,
    )
    write_section(lab.context, "providers.web", settings)
    provider = find_provider(lab.context, WEB_SEARCH_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / WEB_DOCUMENT_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, web_document_search_query(), (provider,), spy_http)
    tavily_queries, searxng_queries = _extract_document_queries(spy_http)
    pdf_items = [
        item
        for item in batch.candidates
        if item.landing_url.lower().endswith(".pdf")
        and item.open_download_urls == (item.landing_url,)
    ]
    tavily_clean = bool(tavily_queries) and all(
        "filetype:pdf" not in item for item in tavily_queries
    )
    searxng_had_pdf = any("filetype:pdf" in query for query in searxng_queries)
    passed = (
        batch.provider_statuses[0].status == "ok"
        and tavily_clean
        and searxng_had_pdf
        and bool(pdf_items)
    )
    return SelfTestCheck(
        sentence=DOCUMENT_SEARCH_SENTENCE,
        passed=passed,
        expected="tavily excludes filetype:pdf, searxng receives it, PDF keeps file link",
        actual=f"tavily={tavily_queries}, searxng={searxng_queries}, pdf_count={len(pdf_items)}",
    )


def check_web_all_removed_skipped(lab: SelfTestLab) -> SelfTestCheck:
    write_section(lab.context, "providers.web", WebProviderSettings(backends=()))
    provider = find_provider(lab.context, WEB_SEARCH_PROVIDER_NAME)
    mode = FixtureMode(kind="replay", directory=lab.fixtures_dir / DDGS_FIXTURE_DIR)
    spy_http = SpyHttpClient(build_http_client(lab.context, mode))
    batch = run_harvest(lab.context, web_default_query(), (provider,), spy_http)
    status = batch.provider_statuses[0].status
    passed = status == "skipped_unconfigured" and not batch.candidates and not spy_http.calls
    return SelfTestCheck(
        sentence=WEB_SKIP_SENTENCE,
        passed=passed,
        expected="status=skipped_unconfigured, 0 calls",
        actual=f"status={status}, calls={len(spy_http.calls)}",
    )


class _SilentJsonHandler(socketserver.StreamRequestHandler):
    @override
    def handle(self) -> None:
        self.rfile.readline()
        content_length = 0
        line = self.rfile.readline()
        while line not in HEADER_END_LINES:
            name, _, value = line.decode("latin-1").partition(":")
            if name.strip().lower() == "content-length":
                content_length = int(value.strip() or "0")
            line = self.rfile.readline()
        if content_length > 0:
            self.rfile.read(content_length)
        head = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: application/json\r\n"
            f"Content-Length: {len(LOOPBACK_JSON_BODY)}\r\n"
            "Connection: close\r\n\r\n"
        )
        self.wfile.write(head.encode("latin-1") + LOOPBACK_JSON_BODY)
        self.wfile.flush()


def _record_loopback_probe(lab: SelfTestLab, probe_dir: Path) -> None:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SilentJsonHandler)
    port = int(server.socket.getsockname()[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        http = build_http_client(lab.context, FixtureMode(kind="record", directory=probe_dir))
        base = f"http://127.0.0.1:{port}"
        http.get_json(
            f"{base}/se",
            {"q": "rag", "site": "stackoverflow"},
            secret_params={"key": lab.secrets.stack_exchange_key},
        )
        http.post_json(
            f"{base}/tavily",
            {"query": "rag", "max_results": 5},
            headers={"Authorization": f"Bearer {lab.secrets.tavily_api_key}"},
        )
        http.post_json(
            f"{base}/exa",
            {"query": "rag", "numResults": 5},
            headers={"x-api-key": lab.secrets.exa_api_key},
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def _find_leaks(paths: list[Path], forbidden: tuple[str, ...]) -> list[str]:
    leaks: list[str] = []
    for file_path in paths:
        if not file_path.is_file():
            continue
        text = file_path.read_text(encoding="utf-8")
        for token in forbidden:
            if token and token in text:
                leaks.append(file_path.name)
                break
    return leaks


def check_no_secret_keys_in_recordings_or_logs(lab: SelfTestLab) -> SelfTestCheck:
    probe_dir = lab.work_dir / "recorded_secret_probe"
    _record_loopback_probe(lab, probe_dir)
    raw_pair = f"{lab.secrets.reddit_client_id}:{lab.secrets.reddit_client_secret}".encode()
    basic_pair = base64.b64encode(raw_pair).decode("ascii")
    forbidden = (
        lab.secrets.stack_exchange_key,
        lab.secrets.reddit_client_id,
        lab.secrets.reddit_client_secret,
        basic_pair,
        lab.secrets.tavily_api_key,
        lab.secrets.exa_api_key,
    )
    recording_files = [
        *sorted(lab.fixtures_dir.rglob("*.json")),
        *sorted(probe_dir.rglob("*.json")),
    ]
    recording_leaks = _find_leaks(recording_files, forbidden)
    log_leaks = _find_leaks([lab.context.logger.log_file], forbidden)
    passed = bool(recording_files) and not recording_leaks and not log_leaks
    return SelfTestCheck(
        sentence=SECRET_LEAK_SENTENCE,
        passed=passed,
        expected="0 leaks in recordings and 0 leaks in run log",
        actual=(
            f"checked={len(recording_files)} recordings, "
            f"recording_leaks={recording_leaks}, log_leaks={log_leaks}"
        ),
    )
