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
    LocalFileSpec,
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


def test_local_file_spec_and_extended_result_contract() -> None:
    spec = LocalFileSpec(
        path=Path("C:/incoming/paper.pdf"),
        ext="PDF",
        size_bytes=128,
        sha256="A" * 64,
        source_uri="tg://docs_bot/42",
    )
    assert spec.ext == ".pdf"
    assert spec.sha256 == "a" * 64
    ok_result = ExtendedFetchResult(
        status="local_file",
        local_file=spec,
        detail="cached telegram file",
    )
    assert ok_result.local_file == spec

    with pytest.raises(ValidationError):
        ExtendedFetchResult(status="local_file", detail="missing local_file")
    with pytest.raises(ValidationError):
        ExtendedFetchResult(status="unavailable", local_file=spec, detail="unexpected local_file")


def test_local_file_spec_rejects_invalid_fields() -> None:
    with pytest.raises(ValidationError):
        LocalFileSpec(
            path=Path("C:/incoming/paper.pdf"),
            ext="../pdf",
            size_bytes=10,
            sha256="a" * 64,
            source_uri="tg://docs_bot/1",
        )
    with pytest.raises(ValidationError):
        LocalFileSpec.model_validate(
            {
                "path": Path("C:/incoming/paper.pdf"),
                "ext": ".pdf",
                "size_bytes": True,
                "sha256": "a" * 64,
                "source_uri": "tg://docs_bot/1",
            }
        )
    with pytest.raises(ValidationError):
        LocalFileSpec(
            path=Path("C:/incoming/paper.pdf"),
            ext=".pdf",
            size_bytes=10,
            sha256="z" * 64,
            source_uri="tg://docs_bot/1",
        )


def test_acquisition_target_metadata_defaults_and_validation() -> None:
    defaulted = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/default"),
        source_kind="academic_paper",
        title="Default Target",
    )
    assert defaulted.authors == ()
    assert defaulted.publication_year is None

    populated = AcquisitionTarget(
        canonical_id=CanonicalSourceId("doi:10.1000/meta"),
        source_kind="book",
        title="Meta Book",
        authors=("Ada Lovelace", "Grace Hopper"),
        publication_year=2024,
    )
    assert populated.authors == ("Ada Lovelace", "Grace Hopper")
    assert populated.publication_year == 2024

    with pytest.raises(ValidationError):
        AcquisitionTarget.model_validate(
            {
                "canonical_id": CanonicalSourceId("doi:10.1000/bad-year"),
                "source_kind": "book",
                "title": "Bad Year",
                "publication_year": True,
            }
        )
