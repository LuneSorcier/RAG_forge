import os
import subprocess
import sys
from pathlib import Path

from m02_runtime.api import RuntimeContext
from m12_extended_access.contracts import MODULE_ID, InstallReport

BROWSERS_PATH_VARIABLE: str = "PLAYWRIGHT_BROWSERS_PATH"


def install_chromium(browsers_dir: Path) -> InstallReport:
    browsers_dir.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, BROWSERS_PATH_VARIABLE: str(browsers_dir)}
    command = [sys.executable, "-m", "playwright", "install", "chromium"]
    try:
        completed = subprocess.run(command, env=environment, check=False)
    except OSError as error:
        return InstallReport(ok=False, detail=f"Could not run the browser installer: {error}")
    if completed.returncode != 0:
        return InstallReport(
            ok=False,
            detail=f"The browser installer failed with exit code {completed.returncode}",
        )
    return InstallReport(ok=True, detail=f"Chromium is installed in {browsers_dir}")


def install_with_logging(context: RuntimeContext) -> InstallReport:
    context.logger.event(MODULE_ID, "INFO", "browser_install_started", {})
    report = install_chromium(context.paths.browsers_dir)
    context.logger.event(
        MODULE_ID, "INFO" if report.ok else "ERROR", "browser_install_finished", {"ok": report.ok}
    )
    return report
