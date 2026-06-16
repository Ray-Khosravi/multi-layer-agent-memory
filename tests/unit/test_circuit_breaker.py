"""Unit tests for the circuit breaker (Phase 16)."""

from datetime import UTC, datetime

import pytest

from core.circuit_breaker import CircuitBreaker, CircuitOpenError, CircuitState
from core.clock import FixedClock
from core.exceptions import DependencyUnavailableError

pytestmark = pytest.mark.unit


async def _ok() -> str:
    return "ok"


async def _fail() -> str:
    raise DependencyUnavailableError("down")


async def test_opens_after_threshold() -> None:
    breaker = CircuitBreaker(failure_threshold=3)
    for _ in range(3):
        with pytest.raises(DependencyUnavailableError):
            await breaker.call(_fail)
    assert breaker.state == CircuitState.OPEN


async def test_open_breaker_rejects_fast() -> None:
    breaker = CircuitBreaker(failure_threshold=1)
    with pytest.raises(DependencyUnavailableError):
        await breaker.call(_fail)
    assert breaker.state == CircuitState.OPEN
    with pytest.raises(CircuitOpenError):
        await breaker.call(_ok)  # not even attempted


async def test_half_open_then_close_on_success() -> None:
    clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
    breaker = CircuitBreaker(failure_threshold=1, recovery_seconds=30, clock=clock)
    with pytest.raises(DependencyUnavailableError):
        await breaker.call(_fail)
    assert breaker.state == CircuitState.OPEN

    clock.advance(seconds=31)
    result = await breaker.call(_ok)  # trial call in half-open succeeds
    assert result == "ok"
    assert breaker.state == CircuitState.CLOSED


async def test_success_resets_failure_count() -> None:
    breaker = CircuitBreaker(failure_threshold=3)
    with pytest.raises(DependencyUnavailableError):
        await breaker.call(_fail)
    await breaker.call(_ok)  # resets
    # Two more failures should not open it (count was reset).
    for _ in range(2):
        with pytest.raises(DependencyUnavailableError):
            await breaker.call(_fail)
    assert breaker.state == CircuitState.CLOSED
