from m02_runtime.api import RuntimeContext
from m06_harvest_core.contracts import HarvestProvider
from m08_books_archives.cli import run_cli
from m08_books_archives.factory import build_book_archive_providers

__all__ = ("book_archive_providers", "main")


def book_archive_providers(
    context: RuntimeContext, *, contact_email: str | None = None
) -> tuple[HarvestProvider, ...]:
    return build_book_archive_providers(context, contact_email=contact_email)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
