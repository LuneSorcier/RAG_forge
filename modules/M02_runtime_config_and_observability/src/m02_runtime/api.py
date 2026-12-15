from m02_runtime.cli import run_cli
from m02_runtime.clocks import CancelToken, FakeClock, SystemClock
from m02_runtime.context import RuntimeContext
from m02_runtime.run_logger import RunLogger, redact_contact_email
from m02_runtime.scripts import char_script, dominant_script
from m02_runtime.session import open_runtime, write_secret, write_section
from m02_runtime.slugs import slugify
from m02_runtime.tls import build_tls_ssl_context

__all__ = (
    "CancelToken",
    "FakeClock",
    "RunLogger",
    "RuntimeContext",
    "SystemClock",
    "build_tls_ssl_context",
    "char_script",
    "dominant_script",
    "main",
    "open_runtime",
    "redact_contact_email",
    "slugify",
    "write_secret",
    "write_section",
)


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()
