import json
from pathlib import Path

import pytest

from m02_runtime.api import open_runtime, write_section
from m02_runtime.contracts import RuntimeOpenRequest
from m03_llm_gateway.api import main
from m03_llm_gateway.contracts import LlmSettings
from m03_llm_gateway.selftest.fake_server import LocalOpenAiServer, allocate_closed_port

JUDGE_KEY = "sk-TEST-DUMMY-123"
JUDGE_OWN_CHECKS = 2


def _judge_like_root(tmp_path: Path) -> Path:
    root = tmp_path / "judge-root"
    (root / "config").mkdir(parents=True)
    (root / "config" / "runtime_config.yaml").write_text(
        'schema_version: "2.0"\n'
        "llm:\n"
        '  base_url: "http://127.0.0.1:11434/v1"\n'
        '  model: "qwen2.5:14b"\n'
        '  api_key_secret: "RAG_FORGE_LLM_API_KEY"\n'
        "  timeout_seconds: 120\n"
        "  max_attempts: 3\n",
        encoding="utf-8",
    )
    (root / "config" / "secrets.env").write_text(
        f"RAG_FORGE_LLM_API_KEY={JUDGE_KEY}\n",
        encoding="utf-8",
    )
    for folder in (".staging", ".runtime", "knowledge-bases", "app-runtime-logs"):
        (root / folder).mkdir()
    return root


def _run_main(monkeypatch: pytest.MonkeyPatch, arguments: list[str]) -> int:
    monkeypatch.setattr("sys.argv", ["rag-forge-m03", *arguments])
    with pytest.raises(SystemExit) as finished:
        main()
    return int(str(finished.value.code))


def test_self_test_reports_all_five_golden_checks_passing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _judge_like_root(tmp_path)
    report = tmp_path / "report.json"
    arguments = [
        "self-test",
        "--root",
        str(root),
        "--cache-root",
        str(tmp_path / "cache"),
        "--report",
        str(report),
    ]
    exit_code = _run_main(monkeypatch, arguments)
    items = json.loads(report.read_text(encoding="utf-8"))
    golden_file = Path(__file__).parent / "acceptance.golden.txt"
    golden = golden_file.read_text(encoding="utf-8").splitlines()
    expected_sentences = [line.removeprefix("[PASS] ") for line in golden[:-JUDGE_OWN_CHECKS]]
    assert [item["sentence"] for item in items] == expected_sentences
    assert [item["actual"] for item in items if not item["passed"]] == []
    assert exit_code == 0
    log_files = list((root / "app-runtime-logs").rglob("*.jsonl"))
    assert len(log_files) == 1
    log_text = log_files[0].read_text(encoding="utf-8")
    assert '"M03"' in log_text
    assert JUDGE_KEY not in log_text


def test_ping_command_prints_pass_when_endpoint_is_reachable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _judge_like_root(tmp_path)
    with LocalOpenAiServer() as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
        exit_code = _run_main(monkeypatch, ["ping", "--root", str(root)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out.strip() == "PASS"


def test_ping_command_prints_degraded_when_endpoint_is_unreachable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _judge_like_root(tmp_path)
    closed_port = allocate_closed_port()
    with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
        write_section(
            context,
            "llm",
            LlmSettings(
                base_url=f"http://127.0.0.1:{closed_port}/v1",
                model="local-test-model",
                timeout_seconds=5,
            ),
        )
    exit_code = _run_main(monkeypatch, ["ping", "--root", str(root)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out.strip() == "DEGRADED"


def test_ping_uses_cwd_by_default_and_handles_invalid_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _judge_like_root(tmp_path)
    monkeypatch.chdir(root)
    with LocalOpenAiServer() as server:
        with open_runtime(RuntimeOpenRequest(repo_root=root, process_kind="selftest")) as context:
            write_section(
                context,
                "llm",
                LlmSettings(base_url=server.base_url, model="local-test-model", timeout_seconds=5),
            )
        assert _run_main(monkeypatch, ["ping"]) == 0
        assert capsys.readouterr().out.strip() == "PASS"

    (root / "config" / "runtime_config.yaml").write_text(
        'schema_version: "2.0"\nllm:\n  timeout_seconds: 0\n',
        encoding="utf-8",
    )
    assert _run_main(monkeypatch, ["ping"]) == 1
    assert capsys.readouterr().out.strip() == "DEGRADED"
