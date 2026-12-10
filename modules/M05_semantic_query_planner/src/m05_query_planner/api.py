from m05_query_planner.cli import run_cli
from m05_query_planner.planner import plan_brief

__all__ = (
    "main",
    "plan_brief",
)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
