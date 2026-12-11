import os
import subprocess
import sys
from pathlib import Path

from m12_extended_access.contracts import InstallReport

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
