import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from m02_runtime.api import open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m09_community_web.contracts import (
    BackendQuotaExhausted,
    CommunityProviderSettings,
    WebProviderSettings,
    WebResult,
)


def test_community_settings_defaults_and_validation() -> None:
    defaults = CommunityProviderSettings()
    assert defaults.reddit_client_id_secret == "RAG_FORGE_REDDIT_CLIENT_ID"
    assert defaults.reddit_client_secret_secret == "RAG_FORGE_REDDIT_CLIENT_SECRET"
    assert defaults.stack_exchange_key_secret == "RAG_FORGE_STACK_EXCHANGE_KEY"
    assert defaults.stack_exchange_sites == ("stackoverflow", "datascience", "stats", "ai")
    assert defaults.wikipedia_enabled is True
    with pytest.raises(ValidationError):
        CommunityProviderSettings(reddit_client_id_secret="   ")
    with pytest.raises(ValidationError):
        CommunityProviderSettings(stack_exchange_key_secret="BAD\nKEY")
    with pytest.raises(ValidationError):
        CommunityProviderSettings(stack_exchange_sites=("stackoverflow", ""))


def test_web_settings_defaults_and_validation() -> None:
    defaults = WebProviderSettings()
    assert defaults.backends == ("tavily", "exa", "searxng", "ddgs")
    assert defaults.tavily_api_key_secret == "RAG_FORGE_TAVILY_API_KEY"
    assert defaults.exa_api_key_secret == "RAG_FORGE_EXA_API_KEY"
    assert defaults.searxng_url == ""
    assert defaults.max_results_per_query == 10
    assert defaults.document_query_variants is True

    empty = WebProviderSettings(backends=())
    assert empty.backends == ()
    local = WebProviderSettings(searxng_url="http://127.0.0.1:8080/")
    assert local.searxng_url == "http://127.0.0.1:8080/"

    with pytest.raises(ValidationError):
        WebProviderSettings(max_results_per_query=0)
    with pytest.raises(ValidationError):
        WebProviderSettings(max_results_per_query=True)
    with pytest.raises(ValidationError):
        WebProviderSettings(searxng_url="ftp://invalid.local")
    with pytest.raises(ValidationError):
        WebProviderSettings(tavily_api_key_secret=" ")


def test_web_result_and_quota_exception() -> None:
    result = WebResult(
        url="https://example.org/guide",
        title="Hybrid Search Guide",
        snippet="Combining BM25 and vector retrieval.",
    )
    assert result.url == "https://example.org/guide"
    error = BackendQuotaExhausted("tavily")
    assert error.backend_name == "tavily"
    assert "tavily" in str(error)


def test_example_runtime_config_loads_m09_sections(tmp_path: Path) -> None:
    repo_config = Path.cwd() / "config" / "runtime_config.example.yaml"
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    shutil.copy2(repo_config, config_dir / "runtime_config.yaml")
    with open_runtime(RuntimeOpenRequest(repo_root=tmp_path, process_kind="selftest")) as context:
        community = context.section("providers.community", CommunityProviderSettings)
        web = context.section("providers.web", WebProviderSettings)
    assert community == CommunityProviderSettings()
    assert web == WebProviderSettings()
