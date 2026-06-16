"""
Error handling (Phase 15).

Maps domain errors (MemoraError subclasses) to a consistent JSON error body and
the right HTTP status. Validation errors from FastAPI/Pydantic become 422. This
keeps internal details out of responses while giving clients a stable shape:

    {"error": "<code>", "message": "<text>", "details": {...}}
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core.exceptions import MemoraError


def _body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": code, "message": message, "details": details or {}}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(MemoraError)
    async def _handle_domain(request: Request, exc: MemoraError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=_body(exc.error_code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_body(
                "validation_error", "Request validation failed", {"errors": exc.errors()}
            ),
        )
