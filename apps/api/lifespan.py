"""
Application lifespan (Instructions section 20.5, Phase 15).

On startup, build the AppContext (unless one was injected for tests). On
shutdown, close Redis clients and the database pool. If a context was injected,
its owner (the test) is responsible for closing it.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from apps.api.context import build_app_context
from apps.api.startup import validate_startup
from core.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    injected = getattr(app.state, "context", None)
    owns_context = injected is None
    if owns_context:
        app.state.context = await build_app_context(get_settings())
        # Fail fast if a dependency is unreachable or the index dim is wrong.
        await validate_startup(app.state.context)
    try:
        yield
    finally:
        if owns_context:
            await app.state.context.aclose()
