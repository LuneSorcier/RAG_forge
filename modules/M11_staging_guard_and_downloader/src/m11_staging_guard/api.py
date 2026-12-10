from contextlib import AbstractContextManager

from m02_runtime.api import RuntimeContext
from m11_staging_guard.cli import run_cli
from m11_staging_guard.contracts import (
    DestinationPolicy,
    DownloadLimits,
    ExtendedAccessPort,
    NoExtendedAccess,
    StagingGuard,
)
from m11_staging_guard.guard import limits_from_settings, open_guard_context

__all__ = (
    "NoExtendedAccess",
    "limits_from_settings",
    "main",
    "open_staging_guard",
)


def open_staging_guard(
    context: RuntimeContext,
    limits: DownloadLimits,
    policy: DestinationPolicy,
    extended: ExtendedAccessPort,
) -> AbstractContextManager[StagingGuard]:
    return open_guard_context(context, limits, policy, extended)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
