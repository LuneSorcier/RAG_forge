from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider, OpenAccessLocator
from m07_scholarly.cli import run_cli
from m07_scholarly.factory import (
    build_open_access_locator,
    build_scholarly_providers,
    build_unpaywall_locator,
)

__all__ = ("main", "open_access_locator", "scholarly_providers", "unpaywall_locator")


def scholarly_providers(
    context: RuntimeContext, *, contact_email: str | None = None
) -> tuple[HarvestProvider, ...]:
    return build_scholarly_providers(context, contact_email=contact_email)


def unpaywall_locator(
    context: RuntimeContext, *, contact_email: str | None = None
) -> OpenAccessLocator:
    return build_unpaywall_locator(context, contact_email=contact_email)


def open_access_locator(
    context: RuntimeContext, *, contact_email: str | None = None
) -> OpenAccessLocator:
    return build_open_access_locator(context, contact_email=contact_email)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
