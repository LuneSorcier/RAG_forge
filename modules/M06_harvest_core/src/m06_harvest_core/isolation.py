from typing import Literal

from m02_runtime.contracts import Cancelled
from m06_harvest_core.contracts import (
    DiscoveredCandidate,
    HarvestProvider,
    HarvestQuery,
    PoliteHttpClient,
    ProviderHttpError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderResponseInvalid,
    ProviderStatus,
    ProviderTimeout,
)

type FailureStatus = Literal["rate_limited", "timeout", "error", "skipped_unconfigured"]
type IsolatedOutcome = tuple[ProviderStatus, tuple[DiscoveredCandidate, ...]]


def failure_status(error: Exception) -> FailureStatus:
    status: FailureStatus
    match error:
        case ProviderNotConfigured():
            status = "skipped_unconfigured"
        case ProviderRateLimited():
            status = "rate_limited"
        case ProviderTimeout():
            status = "timeout"
        case _:
            status = "error"
    return status


def is_provider_error(error: Exception) -> bool:
    return isinstance(
        error,
        (
            ProviderNotConfigured,
            ProviderRateLimited,
            ProviderTimeout,
            ProviderResponseInvalid,
            ProviderHttpError,
        ),
    )


def failure_message(error: Exception) -> str:
    if is_provider_error(error):
        return str(error)
    return f"{type(error).__name__}: {error}"


def run_provider_isolated(
    provider: HarvestProvider, query: HarvestQuery, http: PoliteHttpClient
) -> IsolatedOutcome:
    try:
        found = tuple(provider.search(query, http))
    except Cancelled:
        raise
    except Exception as error:
        failed = ProviderStatus(
            provider_name=provider.name,
            status=failure_status(error),
            candidate_count=0,
            message=failure_message(error),
        )
        return failed, ()
    status = ProviderStatus(provider_name=provider.name, status="ok", candidate_count=len(found))
    return status, found
