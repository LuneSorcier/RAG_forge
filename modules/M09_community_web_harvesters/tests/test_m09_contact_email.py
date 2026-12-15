from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import JsonValue, RuntimeOpenRequest
from m06_harvest_core.contracts import HarvestQuery, LanguageQueries, PoliteHttpClient
from m09_community_web.api import community_web_providers


class _CaptureHttp(PoliteHttpClient):
    def __init__(self) -> None:
        self.headers: list[Mapping[str, str]] = []

    def get_json(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (url, params, secret_params)
        self.headers.append(dict(headers or {}))
        return {"query": {"search": []}}

    def get_text(
        self,
        url: str,
        params: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
        secret_params: Mapping[str, str] | None = None,
    ) -> str:
        _ = (url, params, secret_params, headers)
        return ""

    def post_json(
        self,
        url: str,
        body: Mapping[str, JsonValue],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (url, body, headers)
        return {}

    def post_form(
        self,
        url: str,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> JsonValue:
        _ = (url, form, headers)
        return {}


@pytest.fixture
def m09_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


def test_wikipedia_provider_uses_ephemeral_contact_email(m09_context: RuntimeContext) -> None:
    email = "ephemeral+m09@example.org"
    providers = community_web_providers(m09_context, contact_email=email)
    wiki = next(p for p in providers if p.name == "wikipedia")
    fake_http = _CaptureHttp()
    query = HarvestQuery(
        topic_slug="test",
        language_queries=(
            LanguageQueries(
                language="en", academic_queries=("rag",), book_queries=(), web_queries=()
            ),
        ),
        max_candidates_per_provider_language=5,
    )
    wiki.search(query, fake_http)
    assert len(fake_http.headers) == 1
    assert fake_http.headers[0]["User-Agent"] == f"RAG-Forge/1.0 (contact: {email})"
    assert not m09_context.paths.runtime_config_file.exists()
    assert email not in m09_context.logger.redact_text(email)
