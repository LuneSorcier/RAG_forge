from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from m02_runtime.api import RuntimeContext
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME
from m17_web_ui.handoffs import HandoffBroker
from m17_web_ui.jobs import JobRegistry
from m17_web_ui.routes import build_router
from m17_web_ui.services import WebServices

TEST_TOKEN: str = "pytest-token-0123456789"


def _client(context: RuntimeContext) -> TestClient:
    return TestClient(assemble_app(context, TEST_TOKEN), base_url="http://127.0.0.1:8765")


def test_post_without_token_is_refused(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    reply = client.post("/api/search", json={"topic_slug": "x", "query_text": "y"})
    assert reply.status_code == 403


def test_post_with_foreign_origin_is_refused_even_with_token(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    reply = client.post(
        "/api/search",
        json={"topic_slug": "x", "query_text": "y"},
        headers={AUTH_HEADER_NAME: TEST_TOKEN, "Origin": "https://evil.example"},
    )
    assert reply.status_code == 403


def test_loopback_origin_with_token_reaches_the_route(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    reply = client.post(
        "/api/search",
        json={"topic_slug": "missing-pack", "query_text": "y"},
        headers={AUTH_HEADER_NAME: TEST_TOKEN, "Origin": "http://localhost:8765"},
    )
    assert reply.status_code == 404


def test_unknown_host_header_is_refused(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"Host": "192.168.1.20:8765"}).status_code == 400


def test_get_routes_accept_the_token_in_the_query(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    assert client.get("/api/packs").status_code == 403
    assert client.get("/api/packs", params={"token": TEST_TOKEN}).status_code == 200
    assert client.get("/api/packs", params={"token": "wrong"}).status_code == 403


def test_validation_error_never_echoes_the_submitted_key(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    reply = client.post(
        "/api/setup",
        json={"preset": "nonexistent", "api_key": "sk-ECHO-PROBE-123456"},
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
    )
    assert reply.status_code == 422
    assert "sk-ECHO-PROBE-123456" not in reply.text


def test_index_page_is_served_with_security_headers(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    reply = client.get("/")
    assert reply.status_code == 200
    assert "RAG Forge" in reply.text
    assert reply.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in reply.headers["Content-Security-Policy"]


def test_every_api_route_has_a_description(web_context: RuntimeContext) -> None:
    registry = JobRegistry(web_context, HandoffBroker())
    router = build_router(WebServices(web_context, registry, registry.broker, TEST_TOKEN))
    api_routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert len(api_routes) == 10
    assert all(route.description for route in api_routes)


def test_setup_stores_the_key_and_the_reply_has_no_key(web_context: RuntimeContext) -> None:
    client = _client(web_context)
    reply = client.post(
        "/api/setup",
        json={
            "preset": "custom",
            "base_url": "http://127.0.0.1:9/v1",
            "model": "pytest-model",
            "api_key": "sk-M17-PYTEST-STORED-77",
        },
        headers={AUTH_HEADER_NAME: TEST_TOKEN},
    )
    assert reply.status_code == 200
    assert reply.json()["saved"] is True
    assert "sk-M17-PYTEST-STORED-77" not in reply.text
    stored = web_context.secret("RAG_FORGE_LLM_API_KEY")
    assert stored is not None
    assert stored.get_secret_value() == "sk-M17-PYTEST-STORED-77"
