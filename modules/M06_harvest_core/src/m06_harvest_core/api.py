from m06_harvest_core.cli import run_cli
from m06_harvest_core.harvest import (
    build_http_client,
    resolve_contact_email,
    run_harvest,
    user_agent,
)

__all__ = ("build_http_client", "main", "resolve_contact_email", "run_harvest", "user_agent")


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
