from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from m02_runtime.contracts import CanonicalSourceId
from m11_staging_guard.contracts import (
    AcquisitionTarget,
    BuildFolderBusy,
    DestinationPolicy,
    DownloadLimits,
    ExtendedFetchResult,
    NoExtendedAccess,
    SessionCookie,
    StagedArtifact,
    StagingDeleteFailed,
    StagingOutcome,
    StagingSettings,
    TargetLink,
)


def test_staging_settings_defaults_match_spec() -> None:
    settings = StagingSettings()
    assert settings.max_bytes == 1073741824
    assert settings.timeout_seconds == 1800.0
    assert settings.max_attempts == 3
    assert settings.delete_retry_seconds == 2.0


def test_staging_settings_rejects_booleans_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        StagingSettings.model_validate({"max_bytes": True})
    with pytest.raises(ValidationError):
        StagingSettings.model_validate({"timeout_seconds": False})
    with pytest.raises(ValidationError):
        StagingSettings.model_validate({"unknown_key": 1})


def test_extended_fetch_result_allows_only_user_agent_and_referer_headers() -> None:
    allowed = ExtendedFetchResult(
        status="resolved_url",
        resolved_url="https://example.org/file.pdf",
        cookies=(
            SessionCookie(
                name="sid",
                value=SecretStr("secret-cookie"),
                domain="example.org",
                path="/",
            ),
        ),
        request_headers=(
            ("User-Agent", "TestAgent/1.0"),
            ("Referer", "https://example.org/page"),
        ),
        detail="resolved",
    )
    assert len(allowed.request_headers) == 2

    with pytest.raises(ValidationError):
        ExtendedFetchResult(
            status="resolved_url",
            resolved_url="https://example.org/file.pdf",
            request_headers=(("Authorization", "Bearer leak"),),
            detail="bad header",
        )


def test_no_extended_access_reports_skipped_unconfigured() -> None:
    target = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/test"),
        source_kind="academic_paper",
        title="Sample Paper",
        doi="10.1000/test",
        links=(TargetLink(url="https://example.org/paper.pdf", channel="open_link"),),
    )
    adapter = NoExtendedAccess()
    result = adapter.find(target)
    assert result.status == "skipped_unconfigured"
    assert result.resolved_url is None
    assert result.cookies == ()
    assert result.request_headers == ()


def test_destination_policy_and_limits_validate_fields() -> None:
    policy = DestinationPolicy(
        user_agent="RAG-Forge/1.0 (local research tool)",
        allowed_loopback_ports=(8080, 9090),
    )
    assert policy.allowed_loopback_ports == (8080, 9090)

    limits = DownloadLimits(max_bytes=1024, timeout_seconds=3.0, max_attempts=3)
    assert limits.max_attempts == 3

    with pytest.raises(ValidationError):
        DestinationPolicy(user_agent="   ")
    with pytest.raises(ValidationError):
        DestinationPolicy(user_agent="RAG-Forge/1.0", allowed_loopback_ports=(0,))
    with pytest.raises(ValidationError):
        DestinationPolicy.model_validate(
            {"user_agent": "RAG-Forge/1.0", "allowed_loopback_ports": (True,)}
        )


def test_errors_and_outcome_models_match_messages() -> None:
    busy = BuildFolderBusy()
    assert str(busy) == "Another build is using this app folder"

    locked_path = Path("C:/temp/sample.pdf")
    delete_error = StagingDeleteFailed(locked_path)
    assert delete_error.path == locked_path
    assert (
        str(delete_error) == f"Cannot delete the raw file {locked_path}; close any program using it"
    )

    artifact = StagedArtifact(
        canonical_id=CanonicalSourceId("doi:10.1000/ok"),
        acquisition_channel="open_link",
        resolved_url="https://example.org/ok.pdf",
        path=locked_path,
        byte_size=12,
        sha256_hex="a" * 64,
        content_type_header="application/pdf",
        attempts_used=1,
    )
    outcome = StagingOutcome(status="staged", artifact=artifact)
    assert outcome.status == "staged"
    assert outcome.artifact == artifact
