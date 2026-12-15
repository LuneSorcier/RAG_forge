import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m08_books_archives.api import book_archive_providers


@pytest.fixture
def m08_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


def test_book_archive_providers_accept_ephemeral_email_without_persisting(
    m08_context: RuntimeContext,
) -> None:
    email = "ephemeral+m08@example.org"
    providers = book_archive_providers(m08_context, contact_email=email)
    assert len(providers) == 2
    assert not m08_context.paths.runtime_config_file.exists()
    log_text = m08_context.logger.log_file.read_text(encoding="utf-8")
    assert email not in log_text
    records = [json.loads(line) for line in log_text.splitlines()]
    built = next(r for r in records if r["event"] == "book_archive_providers_built")
    assert built["payload"]["contact_email_configured"] is True
