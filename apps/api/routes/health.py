"""Health and readiness endpoints (Instructions section 16, Phase 15)."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from apps.api.dependencies import Context

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def live() -> dict[str, str]:
    """Liveness: the process is up. No dependency checks."""
    return {"status": "alive"}


@router.get("/health/ready")
async def ready(context: Context) -> JSONResponse:
    """Readiness: required dependencies (Redis, PostgreSQL) are reachable."""
    checks: dict[str, str] = {}
    healthy = True
    try:
        await context.redis_client.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {type(exc).__name__}"
        healthy = False
    try:
        await context.db.ping()
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {type(exc).__name__}"
        healthy = False

    status_code = 200 if healthy else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "ready" if healthy else "not_ready", "checks": checks},
    )
