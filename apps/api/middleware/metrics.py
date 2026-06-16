"""
Metrics middleware (Phase 18).

Records request count and duration per (method, route template, status). The
route TEMPLATE (e.g. /api/v1/users/{user_id}/profile) is used, not the raw path,
to keep label cardinality bounded.
"""

import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from observability.metrics import (
    http_request_duration_seconds,
    http_requests_total,
)


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", request.url.path)


class MetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        path = _route_template(request)
        http_requests_total.labels(request.method, path, str(response.status_code)).inc()
        http_request_duration_seconds.labels(request.method, path).observe(
            time.perf_counter() - start
        )
        return response
