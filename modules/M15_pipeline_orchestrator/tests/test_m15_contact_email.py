import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import DEFAULT_COSINE_FLOOR
from m15_pipeline.contracts import BuildCommand, BuildSettings, ResumeCommand
from m15_pipeline.services import production_planning


def _floored(cosine: float, floor: float) -> float:
    return max(0.0, min(1.0, (cosine - floor) / (1.0 - floor)))


@pytest.fixture
def m15_context(tmp_path: Path) -> Iterator[RuntimeContext]:
    (tmp_path / "config").mkdir()
    cache_root = Path(__file__).resolve().parents[3] / ".runtime"
    request = RuntimeOpenRequest(repo_root=tmp_path, process_kind="cli", cache_root=cache_root)
    with open_runtime(request) as ctx:
        yield ctx


def test_build_and_resume_commands_validate_and_mask_contact_email() -> None:
    cmd = BuildCommand.model_validate({"prompt": "RAG", "contact_email": "  alice+1@example.org "})
    assert cmd.contact_email is not None
    assert cmd.contact_email.get_secret_value() == "alice+1@example.org"
    assert "alice+1@example.org" not in repr(cmd)
    assert "alice+1@example.org" not in cmd.model_dump_json()

    blank_cmd = BuildCommand.model_validate({"prompt": "RAG", "contact_email": "   "})
    assert blank_cmd.contact_email is None

    res = ResumeCommand.model_validate({"topic_slug": "rag", "contact_email": "bob@example.org"})
    assert res.contact_email is not None
    assert res.contact_email.get_secret_value() == "bob@example.org"

    with pytest.raises(ValidationError):
        BuildCommand.model_validate({"prompt": "RAG", "contact_email": "bad-email"})


def test_production_planning_threads_and_redacts_contact_email(
    m15_context: RuntimeContext,
) -> None:
    email = "ephemeral+m15@example.org"
    services = production_planning(m15_context, FakeEmbeddingEngine(), contact_email=email)
    assert len(services.providers) >= 1
    assert not m15_context.paths.runtime_config_file.exists()
    log_text = m15_context.logger.log_file.read_text(encoding="utf-8")
    assert email not in log_text
    assert "ephemeral%2Bm15%40example.org" not in log_text
    records = [json.loads(line) for line in log_text.splitlines()]
    unpaywall = next(r for r in records if r["event"] == "unpaywall_locator_built")
    assert unpaywall["payload"]["configured"] is True


def test_topic_check_thresholds_align_with_cosine_floor_070() -> None:
    min_sim = BuildSettings().min_topic_similarity
    assert DEFAULT_COSINE_FLOOR == 0.70
    assert min_sim == pytest.approx(0.30)
    assert _floored(0.72, DEFAULT_COSINE_FLOOR) < min_sim
    assert _floored(0.85, DEFAULT_COSINE_FLOOR) >= min_sim
