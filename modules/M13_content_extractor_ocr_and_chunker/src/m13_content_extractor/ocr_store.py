import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import httpx
import onnxruntime
import rapidocr

from m02_runtime.api import RuntimeContext, build_tls_ssl_context
from m02_runtime.contracts import ScriptName
from m13_content_extractor.contracts import MODULE_ID, OcrModelReport, OcrRuntimeStatus
from m13_content_extractor.ocr_catalog import (
    ALL_SCRIPTS,
    AVAILABLE_SCRIPTS,
    DET_MODEL_SHA256,
    DET_MODEL_URL,
    det_model_path,
    rec_model_path,
    rec_model_sha256,
    rec_model_url,
)

DOWNLOAD_CHUNK_SIZE: int = 65536
DOWNLOAD_TIMEOUT_SECONDS: float = 120.0


class OcrChecksumError(ValueError):
    @classmethod
    def mismatch(cls, filename: str, actual_sha: str) -> Self:
        return cls(f"SHA-256 mismatch for {filename}: {actual_sha}")


@dataclass(frozen=True)
class OcrDownloadSpec:
    url: str
    sha256: str
    target_path: Path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _is_script_installed(models_dir: Path, script: ScriptName) -> bool:
    det_path = det_model_path(models_dir)
    rec_path = rec_model_path(models_dir, script)
    if rec_path is None:
        return False
    return det_path.is_file() and rec_path.is_file()


def ocr_model_status(
    context: RuntimeContext,
    scripts: frozenset[ScriptName],
) -> OcrModelReport:
    installed: list[ScriptName] = []
    not_installed: list[ScriptName] = []
    unavailable: list[ScriptName] = []
    models_dir = context.paths.models_dir
    for script in ALL_SCRIPTS:
        if script not in scripts:
            continue
        if script not in AVAILABLE_SCRIPTS:
            unavailable.append(script)
        elif _is_script_installed(models_dir, script):
            installed.append(script)
        else:
            not_installed.append(script)
    return OcrModelReport(
        installed=tuple(installed),
        not_installed=tuple(not_installed),
        unavailable=tuple(unavailable),
    )


def download_verified_spec(client: httpx.Client, spec: OcrDownloadSpec) -> None:
    if spec.target_path.is_file() and _sha256_file(spec.target_path) == spec.sha256:
        return
    spec.target_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = spec.target_path.with_suffix(".part")
    digest = hashlib.sha256()
    replaced = False
    try:
        with client.stream("GET", spec.url) as response:
            response.raise_for_status()
            with part_path.open("wb") as handle:
                for chunk in response.iter_bytes(DOWNLOAD_CHUNK_SIZE):
                    digest.update(chunk)
                    handle.write(chunk)
        actual_sha = digest.hexdigest()
        if actual_sha != spec.sha256:
            raise OcrChecksumError.mismatch(spec.target_path.name, actual_sha)
        part_path.replace(spec.target_path)
        replaced = True
    finally:
        if not replaced:
            part_path.unlink(missing_ok=True)


def _build_download_specs(
    models_dir: Path,
    requested_available: list[ScriptName],
) -> list[OcrDownloadSpec]:
    specs = [
        OcrDownloadSpec(
            url=DET_MODEL_URL,
            sha256=DET_MODEL_SHA256,
            target_path=det_model_path(models_dir),
        )
    ]
    for script in requested_available:
        url = rec_model_url(script)
        sha = rec_model_sha256(script)
        target = rec_model_path(models_dir, script)
        if url is not None and sha is not None and target is not None:
            specs.append(OcrDownloadSpec(url=url, sha256=sha, target_path=target))
    return specs


def _download_specs(specs: list[OcrDownloadSpec], client: httpx.Client | None) -> None:
    own_client = client is None
    active_client = (
        client
        if client is not None
        else httpx.Client(
            follow_redirects=True,
            timeout=DOWNLOAD_TIMEOUT_SECONDS,
            verify=build_tls_ssl_context(),
        )
    )
    try:
        for spec in specs:
            download_verified_spec(active_client, spec)
    finally:
        if own_client:
            active_client.close()


def fetch_ocr_models(
    context: RuntimeContext,
    scripts: frozenset[ScriptName],
    client: httpx.Client | None = None,
) -> OcrModelReport:
    requested_available = [
        script for script in ALL_SCRIPTS if script in scripts and script in AVAILABLE_SCRIPTS
    ]
    if requested_available:
        specs = _build_download_specs(context.paths.models_dir, requested_available)
        _download_specs(specs, client)
    report = ocr_model_status(context, scripts)
    context.logger.event(
        MODULE_ID,
        "INFO",
        "ocr_models_fetched",
        {
            "installed_count": len(report.installed),
            "unavailable_count": len(report.unavailable),
        },
    )
    return report


def check_ocr_runtime() -> OcrRuntimeStatus:
    try:
        providers = onnxruntime.get_available_providers()
        _ = rapidocr.RapidOCR
    except (ImportError, OSError, RuntimeError) as exc:
        text = str(exc)
        if "libGL" in text:
            return OcrRuntimeStatus(ok=False, detail=f"Linux: install libgl1 ({text})")
        return OcrRuntimeStatus(ok=False, detail=text)
    if not providers:
        return OcrRuntimeStatus(ok=False, detail="onnxruntime reported no available providers")
    return OcrRuntimeStatus(ok=True, detail=f"providers={','.join(providers)}")
