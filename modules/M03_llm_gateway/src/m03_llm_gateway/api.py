from m03_llm_gateway.cli import run_cli
from m03_llm_gateway.fake_gateway import FakeLlmGateway
from m03_llm_gateway.openai_gateway import OpenAiCompatibleGateway, build_gateway
from m03_llm_gateway.transport import BackoffPolicy

__all__ = (
    "BackoffPolicy",
    "FakeLlmGateway",
    "OpenAiCompatibleGateway",
    "build_gateway",
    "main",
)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
