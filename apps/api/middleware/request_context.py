"""
Request-context middleware (Phase 15).

Assigns a request_id to every request (honoring an inbound X-Request-ID) and
echoes it back in the response header so logs and clients can correlate a call.
"""

from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from core.constants import HEADER_REQUEST_ID
from core.ids import new_request_id


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(HEADER_REQUEST_ID) or new_request_id()
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers[HEADER_REQUEST_ID] = request_id
        return response
