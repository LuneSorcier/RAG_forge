from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from types import MappingProxyType

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from m02_runtime.api import RuntimeContext
from m15_pipeline.api import TelegramSettingsManagerProtocol, create_telegram_settings_manager
from m17_web_ui.contracts import ALLOWED_HOSTS, MODULE_ID, WebUiError
from m17_web_ui.handoffs import HandoffBroker
from m17_web_ui.jobs import JobRegistry
from m17_web_ui.routes import build_router
from m17_web_ui.services import WebServices
from m17_web_ui.telegram_routes import build_telegram_router

SECURITY_HEADERS: MappingProxyType[str, str] = MappingProxyType(
    {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
    }
)


def static_dir() -> Path:
    return Path(__file__).resolve().parent / "static"


type Handler = Callable[[Request], Awaitable[Response]]


def _error_response(_request: Request, error: Exception) -> Response:
    if isinstance(error, WebUiError):
        return JSONResponse({"detail": error.message}, status_code=error.status_code)
    return JSONResponse({"detail": "Request refused"}, status_code=400)


def _invalid_response(_request: Request, error: Exception) -> Response:
    problems: list[dict[str, str]] = []
    if isinstance(error, RequestValidationError):
        problems = [
            {"field": ".".join(str(part) for part in item["loc"]), "message": str(item["msg"])}
            for item in error.errors()
        ]
    return JSONResponse({"detail": problems}, status_code=422)


def _install_request_log(app: FastAPI, context: RuntimeContext) -> None:
    @app.middleware("http")
    async def log_request(request: Request, call_next: Handler) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        if request.url.path.startswith("/api/"):
            context.logger.event(
                MODULE_ID,
                "INFO",
                "web_request",
                {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                },
            )
        return response


def assemble_app(
    context: RuntimeContext,
    token: str,
    telegram_manager: TelegramSettingsManagerProtocol | None = None,
) -> FastAPI:
    registry = JobRegistry(context, HandoffBroker())
    services = WebServices(context, registry, registry.broker, token)
    manager = telegram_manager or create_telegram_settings_manager(context)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        registry.cancel_all()

    app = FastAPI(
        title="RAG Forge", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(ALLOWED_HOSTS))
    app.add_exception_handler(WebUiError, _error_response)
    app.add_exception_handler(RequestValidationError, _invalid_response)
    _install_request_log(app, context)
    app.include_router(build_router(services))
    app.include_router(build_telegram_router(services, manager))
    app.state.auth_token = token
    app.state.telegram_manager = manager

    @app.get("/", description="Serve the local RAG Forge web interface.")
    def index() -> FileResponse:
        return FileResponse(static_dir() / "index.html")

    @app.get(
        "/settings/sources/telegram",
        description="Serve the local RAG Forge Telegram sources settings view.",
    )
    def telegram_settings_page() -> FileResponse:
        return FileResponse(static_dir() / "index.html")

    app.mount("/", StaticFiles(directory=static_dir(), html=True), name="static")
    return app
