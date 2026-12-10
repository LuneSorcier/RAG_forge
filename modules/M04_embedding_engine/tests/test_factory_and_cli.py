from contextlib import AbstractContextManager
from pathlib import Path

import pytest

from m02_runtime.api import RuntimeContext, open_runtime
from m02_runtime.contracts import RuntimeOpenRequest
from m04_embeddings.api import main
from m04_embeddings.cli import run_cli
from m04_embeddings.contracts import DEFAULT_MODEL_ID, EmbeddingModelUnavailable
from m04_embeddings.factory import build_engine
from m04_embeddings.model_store import ModelDescription


def _open_context(root: Path) -> AbstractContextManager[RuntimeContext]:
    return open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest"))


def test_build_engine_refuses_unknown_model_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("m04_embeddings.factory.describe_model", lambda _model_id: None)
    with _open_context(tmp_path) as context:
        with pytest.raises(EmbeddingModelUnavailable) as failure:
            build_engine(context, "no-such-model-id")
        assert str(failure.value) == "embedding model not available: no-such-model-id"


def test_build_engine_refuses_missing_model_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    description = ModelDescription(
        model_id=DEFAULT_MODEL_ID,
        dimensions=384,
        hf_repo="intfloat/multilingual-e5-small",
        model_file="onnx/model.onnx",
    )
    monkeypatch.setattr("m04_embeddings.factory.describe_model", lambda _model_id: description)
    monkeypatch.setattr(
        "m04_embeddings.factory.locate_model_folder",
        lambda _cache_dir, _description: None,
    )
    with _open_context(tmp_path) as context:
        with pytest.raises(EmbeddingModelUnavailable) as failure:
            build_engine(context)
        assert failure.value.model_id == DEFAULT_MODEL_ID
        assert str(failure.value) == "embedding model not available: " + DEFAULT_MODEL_ID


def test_cli_fetch_model_forwards_model_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str | None] = []
    monkeypatch.setattr(
        "m04_embeddings.cli.fetch_model",
        lambda _context, model_id: calls.append(model_id),
    )
    assert run_cli(["fetch-model", "--root", str(tmp_path), "--model-id", "custom/model"]) == 0
    assert calls == ["custom/model"]


def test_cli_fetch_model_defaults_to_settings_model_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str | None] = []
    monkeypatch.setattr(
        "m04_embeddings.cli.fetch_model",
        lambda _context, model_id: calls.append(model_id),
    )
    assert run_cli(["fetch-model", "--root", str(tmp_path)]) == 0
    assert calls == [None]


def test_cli_self_test_forwards_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Path, Path | None, Path]] = []

    def fake_selftest(root: Path, cache_root: Path | None, report: Path) -> int:
        calls.append((root, cache_root, report))
        return 0

    monkeypatch.setattr("m04_embeddings.cli.run_m04_selftest", fake_selftest)
    report = tmp_path / "report.json"
    assert (
        run_cli(
            [
                "self-test",
                "--root",
                str(tmp_path),
                "--cache-root",
                str(tmp_path / "cache"),
                "--report",
                str(report),
            ]
        )
        == 0
    )
    assert calls == [(tmp_path, tmp_path / "cache", report)]


def test_cli_rejects_unknown_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as failure:
        run_cli(["bogus-command"])
    assert failure.value.code == 2


def test_main_exits_with_cli_return_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("m04_embeddings.api.run_cli", lambda _arguments=None: 7)
    with pytest.raises(SystemExit) as failure:
        main()
    assert failure.value.code == 7
