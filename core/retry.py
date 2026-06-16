"""
Retry policy (Instructions section 20.2, Phase 16).

Only TRANSIENT failures are retried. The classifier encodes the spec's lists:

  Retryable      : dependency timeouts, dependency unavailability.
  NOT retryable  : validation, auth, isolation, not-found, concurrency conflict,
                   invalid status, unknown tool, malformed provider output.

`retry_async` wraps an async operation with bounded exponential backoff + jitter
and re-raises the final error so the caller can map it.
"""

from collections.abc import Awaitable, Callable

from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from core.exceptions import DependencyTimeoutError, DependencyUnavailableError

# Explicit allowlist of retryable exception types.
_RETRYABLE_TYPES = (DependencyTimeoutError, DependencyUnavailableError)


def is_retryable(exc: BaseException) -> bool:
    """True only for transient failures that are safe to retry."""
    return isinstance(exc, _RETRYABLE_TYPES)


async def retry_async[T](
    operation: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = 3,
    base_delay: float = 0.02,
    max_delay: float = 0.5,
) -> T:
    """Run `operation`, retrying only transient failures up to max_attempts."""
    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(max(1, max_attempts)),
        wait=wait_exponential_jitter(initial=base_delay, max=max_delay),
        retry=retry_if_exception(is_retryable),
        reraise=True,
    ):
        with attempt:
            return await operation()
    raise RuntimeError("unreachable")  # pragma: no cover
