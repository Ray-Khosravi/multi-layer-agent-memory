"""
Domain exception hierarchy.

Every error the application raises intentionally should be a subclass of
MemoraError. This lets the API error-handling middleware (Phase 15) map domain
errors to HTTP responses without catching bare Exception.

Rules:
  * Never `except Exception: pass` (see Instructions section 25.8).
  * Expected, recoverable conditions raise a specific subclass below.
  * Unexpected conditions propagate or are wrapped in MemoraError with context.
"""

from typing import Any


class MemoraError(Exception):
    """Base class for all application-specific errors."""

    # Default HTTP status the API layer should use; subclasses override.
    http_status: int = 500
    # Stable machine-readable code returned in API error bodies.
    error_code: str = "internal_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


# --- Validation / bad input ------------------------------------------------
class ValidationError(MemoraError):
    """Input failed validation. Not retryable."""

    http_status = 422
    error_code = "validation_error"


class NotFoundError(MemoraError):
    """A requested resource does not exist."""

    http_status = 404
    error_code = "not_found"


class AlreadyExistsError(MemoraError):
    """A resource was created that already exists."""

    http_status = 409
    error_code = "already_exists"


# --- Security / isolation --------------------------------------------------
class AuthenticationError(MemoraError):
    """The caller could not be authenticated."""

    http_status = 401
    error_code = "authentication_error"


class AuthorizationError(MemoraError):
    """The caller is authenticated but not allowed to perform this action."""

    http_status = 403
    error_code = "authorization_error"


class UserIsolationError(AuthorizationError):
    """
    A cross-user access attempt was detected.

    This is a hard security boundary: one user must never reach another user's
    memory. Raising this is always a defect-or-attack signal, never routine.
    """

    error_code = "user_isolation_violation"


# --- Concurrency -----------------------------------------------------------
class ConcurrencyConflictError(MemoraError):
    """
    An optimistic-concurrency version check failed.

    The caller read version N, but the stored record is now at a newer version.
    Retry after re-reading. Not retryable automatically without a fresh read.
    """

    http_status = 409
    error_code = "concurrency_conflict"


class DuplicateRequestError(MemoraError):
    """An idempotency key was reused for a request still in flight."""

    http_status = 409
    error_code = "duplicate_request"


class RateLimitError(MemoraError):
    """The caller exceeded the allowed request rate."""

    http_status = 429
    error_code = "rate_limited"


# --- Memory-specific -------------------------------------------------------
class MemoryError(MemoraError):
    """Base for memory-layer errors."""

    error_code = "memory_error"


class InvalidMemoryStatusError(MemoryError):
    """An operation was attempted against a memory in an invalid status."""

    http_status = 409
    error_code = "invalid_memory_status"


class EmbeddingDimensionMismatchError(MemoryError):
    """
    Configured embedding dimension does not match the vector index dimension.

    Raised at startup so the application fails fast rather than writing
    unusable vectors. See Instructions section 7.2.
    """

    http_status = 500
    error_code = "embedding_dimension_mismatch"


# --- External dependencies -------------------------------------------------
class DependencyError(MemoraError):
    """Base for failures talking to an external dependency."""

    http_status = 503
    error_code = "dependency_error"


class DependencyTimeoutError(DependencyError):
    """An external call exceeded its configured timeout. May be retryable."""

    error_code = "dependency_timeout"


class DependencyUnavailableError(DependencyError):
    """An external dependency is unreachable. May be retryable."""

    error_code = "dependency_unavailable"


class LLMError(DependencyError):
    """Base for chat/embedding provider errors."""

    http_status = 502
    error_code = "llm_error"


class LLMResponseError(LLMError):
    """The provider returned a response that could not be parsed. Not retryable."""

    error_code = "llm_response_error"


# --- Tools -----------------------------------------------------------------
class ToolError(MemoraError):
    """Base for tool-execution errors."""

    http_status = 502
    error_code = "tool_error"


class ToolValidationError(ToolError):
    """Tool input or output failed schema validation. Not retryable."""

    http_status = 422
    error_code = "tool_validation_error"


class UnknownToolError(ToolError):
    """A tool name was requested that is not in the registry allowlist."""

    http_status = 400
    error_code = "unknown_tool"
