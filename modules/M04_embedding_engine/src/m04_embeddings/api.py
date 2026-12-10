from m04_embeddings.cli import run_cli
from m04_embeddings.factory import build_engine, fetch_model
from m04_embeddings.fake_engine import FakeEmbeddingEngine
from m04_embeddings.fastembed_engine import FastEmbedEngine

__all__ = (
    "FakeEmbeddingEngine",
    "FastEmbedEngine",
    "build_engine",
    "fetch_model",
    "main",
)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
