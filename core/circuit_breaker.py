"""
Circuit breaker (Instructions section 20.6, Phase 16).

Protects against hammering an unstable dependency. After `failure_threshold`
consecutive failures the breaker OPENS and rejects calls immediately (fail fast)
for `recovery_seconds`. It then allows one trial call (HALF_OPEN); success CLOSES
it, another failure re-OPENS it.

The clock is injectable so recovery timing is deterministic in tests.
"""

from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import TypeVar

from core.clock import SYSTEM_CLOCK, Clock
from core.exceptions import DependencyError

T = TypeVar("T")


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(DependencyError):
    """Raised when the breaker is open and rejects a call immediately."""

    error_code = "circuit_open"


class CircuitBreaker:
    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        recovery_seconds: float = 30.0,
        clock: Clock = SYSTEM_CLOCK,
        name: str = "default",
    ) -> None:
        self._failure_threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._clock = clock
        self._name = name
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> CircuitState:
        return self._state

    def _seconds_since_open(self) -> float:
        if self._opened_at is None:
            return 0.0
        return self._clock.now().timestamp() - self._opened_at

    async def call(self, operation: Callable[[], Awaitable[T]]) -> T:
        if self._state == CircuitState.OPEN:
            if self._seconds_since_open() >= self._recovery_seconds:
                self._state = CircuitState.HALF_OPEN
            else:
                raise CircuitOpenError("Circuit is open", details={"breaker": self._name})

        try:
            result = await operation()
        except Exception:
            self._record_failure()
            raise
        else:
            self._record_success()
            return result

    def _record_failure(self) -> None:
        self._failures += 1
        if self._state == CircuitState.HALF_OPEN or self._failures >= self._failure_threshold:
            self._state = CircuitState.OPEN
            self._opened_at = self._clock.now().timestamp()

    def _record_success(self) -> None:
        self._failures = 0
        self._state = CircuitState.CLOSED
        self._opened_at = None
