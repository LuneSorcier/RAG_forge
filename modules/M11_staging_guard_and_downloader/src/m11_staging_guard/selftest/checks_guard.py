import os
import subprocess
import sys
from pathlib import Path
from typing import BinaryIO

from m11_staging_guard.contracts import NoExtendedAccess, StagingDeleteFailed
from m11_staging_guard.guard import open_staging_guard
from m11_staging_guard.selftest.checks_download import (
    SelfTestCheck,
    SelfTestLab,
    make_target,
    staging_file_count,
)

SENTENCE_BUSY: str = (
    "A second build started at the same time is refused with "
    '"Another build is using this app folder"'
)
SENTENCE_CRASH: str = "After a simulated crash during processing, the staging folder is empty"
SENTENCE_SSRF: str = (
    "A link to this computer or the local network (such as 192.168.1.10) is refused"
)
SENTENCE_UNDELETABLE: str = (
    "A raw file that cannot be deleted stops the build with a message naming the file"
)
BUSY_MESSAGE: str = "Another build is using this app folder"


def _spawn_second_build_probe(locks_dir: Path) -> tuple[int, str]:
    locks_repr = repr(str(locks_dir))
    lines = (
        "import dataclasses, tempfile",
        "from pathlib import Path",
        "from m02_runtime.api import open_runtime",
        "from m02_runtime.contracts import RuntimeOpenRequest",
        "from m11_staging_guard.api import (",
        "    NoExtendedAccess,",
        "    limits_from_settings,",
        "    open_staging_guard,",
        ")",
        "from m11_staging_guard.contracts import BuildFolderBusy, DestinationPolicy",
        "with tempfile.TemporaryDirectory() as probe_tmp:",
        "    req = RuntimeOpenRequest(repo_root=Path(probe_tmp), process_kind='selftest')",
        "    with open_runtime(req) as raw_ctx:",
        f"        shared_paths = dataclasses.replace(raw_ctx.paths, locks_dir=Path({locks_repr}))",
        "        ctx = dataclasses.replace(raw_ctx, paths=shared_paths)",
        "        try:",
        "            with open_staging_guard(",
        "                ctx,",
        "                limits_from_settings(ctx),",
        "                DestinationPolicy(user_agent='RAG-Forge/1.0 (probe)'),",
        "                NoExtendedAccess(),",
        "            ):",
        "                raise SystemExit(2)",
        "        except BuildFolderBusy as err:",
        "            print(err)",
        "            raise SystemExit(0)",
    )
    proc = subprocess.run(
        [sys.executable, "-c", "\n".join(lines)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return (proc.returncode, (proc.stdout or proc.stderr).strip())


def check_second_build_busy(lab: SelfTestLab) -> SelfTestCheck:
    with open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()):
        exit_code, output = _spawn_second_build_probe(lab.context.paths.locks_dir)
    passed = exit_code == 0 and BUSY_MESSAGE in output
    return SelfTestCheck(
        sentence=SENTENCE_BUSY,
        passed=passed,
        expected=BUSY_MESSAGE,
        actual=f"exit={exit_code}, output={output}",
    )


def _trigger_processing_crash(lab: SelfTestLab, seen_files: list[bool]) -> None:
    target = make_target("doi:10.1000/crash", f"{lab.server.base_url}/normal.pdf")
    with (
        open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()) as grd,
        grd.acquire(target) as outcome,
    ):
        existed = (
            outcome.status == "staged"
            and outcome.artifact is not None
            and outcome.artifact.path.is_file()
        )
        seen_files.append(existed)
        crash_text = "simulated processing crash"
        raise RuntimeError(crash_text)


def check_crash_cleanup(lab: SelfTestLab) -> SelfTestCheck:
    seen_files: list[bool] = []
    crashed = False
    try:
        _trigger_processing_crash(lab, seen_files)
    except RuntimeError:
        crashed = True
    existed_before_crash = bool(seen_files) and seen_files[0]
    remaining = staging_file_count(lab.context)
    passed = existed_before_crash and crashed and remaining == 0
    return SelfTestCheck(
        sentence=SENTENCE_CRASH,
        passed=passed,
        expected="file present before crash, 0 files after crash",
        actual=f"before={existed_before_crash}, crashed={crashed}, remaining={remaining}",
    )


def check_private_network_refused(lab: SelfTestLab) -> SelfTestCheck:
    before_hits = len(lab.server.hits("/normal.pdf"))
    lan_target = make_target("doi:10.1000/lan", "http://192.168.1.10/paper.pdf")
    loop_target = make_target("doi:10.1000/loopback", f"{lab.server.base_url}/normal.pdf")
    with open_staging_guard(lab.context, lab.limits, lab.strict_policy, NoExtendedAccess()) as grd:
        with grd.acquire(lan_target) as lan_outcome:
            lan_status = lan_outcome.status
        with grd.acquire(loop_target) as loop_outcome:
            loop_status = loop_outcome.status
    new_hits = len(lab.server.hits("/normal.pdf")) - before_hits
    remaining = staging_file_count(lab.context)
    passed = lan_status == "failed" and loop_status == "failed" and new_hits == 0 and remaining == 0
    return SelfTestCheck(
        sentence=SENTENCE_SSRF,
        passed=passed,
        expected="both LAN and unallowed loopback refused with 0 hits",
        actual=f"lan={lan_status}, loopback={loop_status}, hits={new_hits}, remaining={remaining}",
    )


def _run_locked_delete_attempt(
    lab: SelfTestLab,
    held: list[BinaryIO],
    recorded_paths: list[Path],
) -> str:
    target = make_target("doi:10.1000/locked", f"{lab.server.base_url}/normal.pdf")
    staging_dir = lab.context.paths.staging_dir
    with open_staging_guard(
        lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()
    ) as grd:
        try:
            with grd.acquire(target) as outcome:
                if outcome.artifact is not None:
                    recorded_paths.append(outcome.artifact.path)
                    if os.name == "nt":
                        held.append(outcome.artifact.path.open("rb"))
                    else:
                        staging_dir.chmod(0o500)
        except StagingDeleteFailed as err:
            return str(err)
    return ""


def check_undeletable_stops_build(lab: SelfTestLab) -> SelfTestCheck:
    held: list[BinaryIO] = []
    recorded_paths: list[Path] = []
    staging_dir = lab.context.paths.staging_dir
    try:
        error_message = _run_locked_delete_attempt(lab, held, recorded_paths)
    finally:
        for handle in held:
            handle.close()
        if os.name != "nt":
            staging_dir.chmod(0o700)
        with open_staging_guard(lab.context, lab.limits, lab.loopback_policy, NoExtendedAccess()):
            pass
    staged_path = recorded_paths[0] if recorded_paths else None
    remaining = staging_file_count(lab.context)
    passed = (
        staged_path is not None
        and str(staged_path) in error_message
        and error_message.startswith("Cannot delete the raw file ")
        and remaining == 0
    )
    return SelfTestCheck(
        sentence=SENTENCE_UNDELETABLE,
        passed=passed,
        expected="StagingDeleteFailed naming the locked file, then cleaned",
        actual=f"message={error_message!r}, remaining={remaining}",
    )
