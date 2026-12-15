from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider
from m09_community_web.backends_ddgs import DdgsBackend
from m09_community_web.backends_http import (
    ExaBackend,
    FakeWebSearchBackend,
    SearxngBackend,
    TavilyBackend,
)
from m09_community_web.cli import run_cli
from m09_community_web.factory import build_community_web_providers

__all__ = (
    "DdgsBackend",
    "ExaBackend",
    "FakeWebSearchBackend",
    "SearxngBackend",
    "TavilyBackend",
    "community_web_providers",
    "main",
)


def community_web_providers(
    context: RuntimeContext, *, contact_email: str | None = None
) -> tuple[HarvestProvider, ...]:
    return build_community_web_providers(context, contact_email=contact_email)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
