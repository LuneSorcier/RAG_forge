import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, Field

from m02_runtime.api import open_runtime
from m02_runtime.contracts import ConfigInvalid, RuntimeOpenRequest
from m04_embeddings.contracts import EmbeddingModelUnavailable
from m04_embeddings.factory import build_engine
from m04_embeddings.fastembed_engine import MODULE_ID
from m04_embeddings.vectors import cosine_similarity

BLOCKED_EVENTS: frozenset[str] = frozenset(
    {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"}
)
PROBE_TEXTS: tuple[str, ...] = ("hybrid search", "búsqueda híbrida")


class OfflineProbeResult(BaseModel, frozen=True, extra="forbid"):
    vectors: int = Field(default=0, description="Number of vectors embedded without network")
    dimensions: int = Field(default=0, description="Length of each embedded vector")
    cosine: float = Field(default=0.0, description="Cosine between the two probe texts")
    network_attempts: int = Field(default=0, description="Socket calls refused by the blocker")
    error: str | None = Field(default=None, description="Failure text when the probe broke")


class NetworkBlocker:
    def __init__(self) -> None:
        self._refused: list[str] = []

    @property
    def refused_count(self) -> int:
        return len(self._refused)

    def __call__(self, event: str, arguments: tuple[object, ...]) -> None:
        _ = arguments
        if event in BLOCKED_EVENTS:
            self._refused.append(event)
            raise ConnectionRefusedError(event)


def _probe(app_root: Path, cache_root: Path, blocker: NetworkBlocker) -> OfflineProbeResult:
    request = RuntimeOpenRequest(repo_root=app_root, process_kind="selftest", cache_root=cache_root)
    with open_runtime(request) as context:
        engine = build_engine(context)
        batch = engine.embed(PROBE_TEXTS, "query")
        first, second = batch.vectors
        result = OfflineProbeResult(
            vectors=len(batch.vectors),
            dimensions=batch.dimensions,
            cosine=cosine_similarity(first, second),
            network_attempts=blocker.refused_count,
        )
        context.logger.event(
            MODULE_ID,
            "INFO",
            "offline_probe",
            {"vectors": result.vectors, "network_attempts": result.network_attempts},
        )
    return result


def run_probe(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="m04-offline-probe")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--cache-root", type=Path, required=True)
    parsed = parser.parse_args(arguments)
    blocker = NetworkBlocker()
    sys.addaudithook(blocker)
    try:
        result = _probe(parsed.root, parsed.cache_root, blocker)
    except (EmbeddingModelUnavailable, ConfigInvalid, OSError, ValueError) as error:
        result = OfflineProbeResult(
            network_attempts=blocker.refused_count,
            error=f"{type(error).__name__}: {error}",
        )
    sys.stdout.write(result.model_dump_json() + "\n")
    return 0 if result.error is None else 1


if __name__ == "__main__":
    raise SystemExit(run_probe())
