from collections.abc import Iterator
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest

TEST_KEY: str = "sk-M17-PYTEST-KEY-001"


@pytest.fixture
def web_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={TEST_KEY}\n", encoding="utf-8"
    )
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="web", cache_root=cache_root)
    with open_runtime(request) as context:
        yield context
