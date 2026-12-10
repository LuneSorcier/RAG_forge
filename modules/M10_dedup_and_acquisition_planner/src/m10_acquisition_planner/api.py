from m10_acquisition_planner.cli import run_cli
from m10_acquisition_planner.planner import (
    apply_operator_selection,
    build_plan,
    plan_from_json,
    plan_to_json,
)

__all__ = (
    "apply_operator_selection",
    "build_plan",
    "main",
    "plan_from_json",
    "plan_to_json",
)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
