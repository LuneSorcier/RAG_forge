import os
import subprocess
import sys

from m02_runtime.api import RuntimeContext
from m04_embeddings.contracts import E5_DIMENSIONS
from m04_embeddings.selftest.checks import OFFLINE_SENTENCE, SelfTestCheck
from m04_embeddings.selftest.offline_probe import OfflineProbeResult

PROBE_MODULE: str = "m04_embeddings.selftest.offline_probe"
DEAD_PROXY: str = "http://127.0.0.1:9"
PROBE_TIMEOUT_SECONDS: float = 600.0
PROXY_VARIABLES: tuple[str, ...] = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)
OFFLINE_SWITCHES: tuple[str, ...] = (
    "HF_HUB_OFFLINE",
    "TRANSFORMERS_OFFLINE",
    "NO_PROXY",
    "no_proxy",
)


def _blocked_environment() -> dict[str, str]:
    environment = dict(os.environ)
    for name in OFFLINE_SWITCHES:
        environment.pop(name, None)
    for name in PROXY_VARIABLES:
        environment[name] = DEAD_PROXY
    environment["PYTHONUTF8"] = "1"
    return environment


def _last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "{}"


def check_offline(context: RuntimeContext) -> SelfTestCheck:
    command = [
        sys.executable,
        "-m",
        PROBE_MODULE,
        "--root",
        str(context.paths.repo_root),
        "--cache-root",
        str(context.paths.models_dir.parent),
    ]
    finished = subprocess.run(
        command,
        env=_blocked_environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=PROBE_TIMEOUT_SECONDS,
        check=False,
    )
    result = OfflineProbeResult.model_validate_json(_last_line(finished.stdout))
    passed = (
        finished.returncode == 0
        and result.error is None
        and result.vectors == 2
        and result.dimensions == E5_DIMENSIONS
        and result.network_attempts == 0
    )
    return SelfTestCheck(
        sentence=OFFLINE_SENTENCE,
        passed=passed,
        expected=f"2 vectors of {E5_DIMENSIONS} numbers with every network call refused",
        actual=(
            f"exit={finished.returncode}, vectors={result.vectors}, "
            f"dimensions={result.dimensions}, network_attempts={result.network_attempts}, "
            f"error={result.error}"
        ),
    )
