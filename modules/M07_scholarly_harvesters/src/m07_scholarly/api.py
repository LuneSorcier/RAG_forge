from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider, OpenAccessLocator
from m07_scholarly.cli import run_cli
from m07_scholarly.factory import build_scholarly_providers, build_unpaywall_locator

__all__ = ("main", "scholarly_providers", "unpaywall_locator")


def scholarly_providers(context: RuntimeContext) -> tuple[HarvestProvider, ...]:
    return build_scholarly_providers(context)


def unpaywall_locator(context: RuntimeContext) -> OpenAccessLocator:
    return build_unpaywall_locator(context)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
