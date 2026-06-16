"""
FastAPI application factory (Phase 15/18).

create_app() builds the app with middleware, error handlers, metrics, optional
tracing, and all routers. A pre-built AppContext can be injected (tests);
otherwise the lifespan builds one at startup.
"""

from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from apps.api.context import AppContext
from apps.api.lifespan import lifespan
from apps.api.middleware.error_handler import register_exception_handlers
from apps.api.middleware.metrics import MetricsMiddleware
from apps.api.middleware.request_context import RequestContextMiddleware
from apps.api.routes import (
    consent,
    conversations,
    health,
    memories,
    profiles,
    system,
    trips,
)
from core.config import get_settings
from observability.logging import configure_logging
from observability.metrics import render_metrics
from observability.tracing import setup_tracing

# Static demo UI lives at <repo>/frontend.
_FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


def create_app(context: AppContext | None = None) -> FastAPI:
    settings = get_settings()
    configure_logging(
        level=settings.app.log_level,
        json_output=settings.app.app_env != "development",
    )
    app = FastAPI(title=settings.app.app_name, version="0.1.0", lifespan=lifespan)

    # Inject a pre-built context (tests) so lifespan does not build its own.
    if context is not None:
        app.state.context = context

    app.add_middleware(MetricsMiddleware)
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    if settings.observability.otel_enabled:
        setup_tracing(
            app,
            enabled=True,
            endpoint=settings.observability.otel_exporter_otlp_endpoint,
            service_name=settings.app.app_name,
        )

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        payload, content_type = render_metrics()
        return Response(content=payload, media_type=content_type)

    app.include_router(health.router)
    app.include_router(conversations.router)
    app.include_router(profiles.router)
    app.include_router(memories.router)
    app.include_router(consent.router)
    app.include_router(trips.router)
    app.include_router(system.router)

    # Static demo UI: a single-page visualizer of the three memory layers.
    if _FRONTEND_DIR.is_dir():
        app.mount(
            "/static", StaticFiles(directory=str(_FRONTEND_DIR)), name="static"
        )

        @app.get("/", include_in_schema=False)
        async def index() -> FileResponse:
            return FileResponse(str(_FRONTEND_DIR / "index.html"))

    return app


# Default ASGI app for `uvicorn apps.api.main:app`.
app = create_app()
