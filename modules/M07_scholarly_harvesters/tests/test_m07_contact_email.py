import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m07_scholarly.api import scholarly_providers, unpaywall_locator


@pytest.fixture
def m07_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


def test_scholarly_and_unpaywall_accept_ephemeral_email_without_persisting(
    m07_context: RuntimeContext,
) -> None:
    email = "ephemeral+m07@example.org"
    providers = scholarly_providers(m07_context, contact_email=email)
    assert len(providers) == 7
    unpaywall_locator(m07_context, contact_email=email)

    assert not m07_context.paths.runtime_config_file.exists()
    log_text = m07_context.logger.log_file.read_text(encoding="utf-8")
    assert email not in log_text
    assert "ephemeral%2Bm07%40example.org" not in log_text
    records = [json.loads(line) for line in log_text.splitlines()]
    built = next(r for r in records if r["event"] == "scholarly_providers_built")
    assert built["payload"]["contact_email_configured"] is True
    unpaywall = next(r for r in records if r["event"] == "unpaywall_locator_built")
    assert unpaywall["payload"]["configured"] is True


def test_unpaywall_blank_ephemeral_email_stays_unconfigured(m07_context: RuntimeContext) -> None:
    unpaywall_locator(m07_context, contact_email="   ")
    records = [
        json.loads(line)
        for line in m07_context.logger.log_file.read_text(encoding="utf-8").splitlines()
    ]
    unpaywall = next(r for r in records if r["event"] == "unpaywall_locator_built")
    assert unpaywall["payload"]["configured"] is False
