from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m06_harvest_core.api import build_http_client
from m06_harvest_core.contracts import (
    FixtureMode,
    HarvestSettings,
    PoliteHttpClient,
    ProviderResponseInvalid,
    ProviderTimeout,
)
from m06_harvest_core.selftest.server import CannedAnswer, LoopbackServer, ServerHit

SECRET = "wire-secret-value-77"
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy")


def answer(hit: ServerHit) -> CannedAnswer:
    if hit.path == "/slow":
        return CannedAnswer(200, '{"late": true}', delay_seconds=1.5)
    return CannedAnswer(200, '{"ok": true}')


@pytest.fixture
def server() -> Iterator[LoopbackServer]:
    running = LoopbackServer(answer)
    running.start()
    yield running
    running.stop()


@pytest.fixture
def context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[RuntimeContext]:
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")
    with open_runtime(request) as opened:
        settings = HarvestSettings(
            contact_email="ops@example.org",
            request_timeout_seconds=0.5,
            per_host_min_interval_seconds=0.0,
        )
        write_section(opened, "harvest", settings)
        yield opened


def live(context: RuntimeContext) -> PoliteHttpClient:
    return build_http_client(context, FixtureMode(kind="live"))


def test_secret_params_reach_the_wire_only(
    context: RuntimeContext, server: LoopbackServer, tmp_path: Path
) -> None:
    directory = tmp_path / "fx"
    client = build_http_client(context, FixtureMode(kind="record", directory=directory))
    url = f"{server.base_url}/search?fixed=1"
    assert client.get_json(url, {"q": "t"}, secret_params={"key": SECRET}) == {"ok": True}
    hit = server.hits("/search")[0]
    assert dict(hit.query) == {"fixed": "1", "q": "t", "key": SECRET}
    assert hit.user_agent == "RAG-Forge/1.0 (contact: ops@example.org)"
    files = list(directory.glob("*.json"))
    assert len(files) == 1
    assert SECRET not in files[0].name
    assert SECRET not in files[0].read_text(encoding="utf-8")
    context.logger.event("M06", "INFO", "probe", {"value": SECRET})
    assert SECRET not in context.logger.log_file.read_text(encoding="utf-8")


def test_existing_query_kept_without_extra_params(
    context: RuntimeContext, server: LoopbackServer
) -> None:
    live(context).get_text(f"{server.base_url}/plain?a=1&b=", {})
    assert dict(server.hits("/plain")[0].query) == {"a": "1"}


def test_post_json_and_form_reach_server(context: RuntimeContext, server: LoopbackServer) -> None:
    client = live(context)
    assert client.post_json(f"{server.base_url}/json", {"q": "x"}) == {"ok": True}
    assert client.post_form(f"{server.base_url}/form", {"g": "y"}) == {"ok": True}
    methods = [(hit.method, hit.path) for hit in server.hits()]
    assert methods == [("POST", "/json"), ("POST", "/form")]


def test_timeout_is_not_retried(context: RuntimeContext, server: LoopbackServer) -> None:
    url = f"{server.base_url}/slow"
    with pytest.raises(ProviderTimeout) as raised:
        live(context).get_json(url, {}, secret_params={"key": SECRET})
    assert len(server.hits("/slow")) == 1
    assert SECRET not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__


@pytest.mark.parametrize("url", ["ftp://127.0.0.1/x", "http://[bad-host/x"])
def test_other_httpx_errors_become_response_invalid(context: RuntimeContext, url: str) -> None:
    with pytest.raises(ProviderResponseInvalid) as raised:
        live(context).get_json(url, {}, secret_params={"key": SECRET})
    assert SECRET not in str(raised.value)
    assert raised.value.__cause__ is None
