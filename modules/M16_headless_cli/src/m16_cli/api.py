import sys
from collections.abc import Sequence
from pathlib import Path

from m16_cli.contracts import ExitCode
from m16_cli.runner import CliRuntimeOptions, execute_cli
from m16_cli.selftest.harness import run_m16_selftest
from m16_cli.terminal import system_terminal

__all__ = ("main", "run_cli")


def run_cli(argv: Sequence[str]) -> ExitCode:
    options = CliRuntimeOptions(
        terminal=system_terminal(),
        repo_root=Path.cwd(),
        selftest_runner=run_m16_selftest,
    )
    return execute_cli(argv, options)


def main() -> None:
    raise SystemExit(run_cli(sys.argv[1:]))


if __name__ == "__main__":
    main()
