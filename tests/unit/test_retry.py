"""Unit tests for the retry policy (Phase 16)."""

import pytest

from core.exceptions import (
    DependencyTimeoutError,
    DependencyUnavailableError,
    LLMResponseError,
    UserIsolationError,
    ValidationError,
)
from core.retry import is_retryable, retry_async

pytestmark = pytest.mark.unit


def test_transient_errors_are_retryable() -> None:
    assert is_retryable(DependencyTimeoutError("x"))
    assert is_retryable(DependencyUnavailableError("x"))


def test_permanent_errors_are_not_retryable() -> None:
    assert not is_retryable(ValidationError("x"))
    assert not is_retryable(UserIsolationError("x"))
    assert not is_retryable(LLMResponseError("x"))


async def test_retry_succeeds_after_transient_failures() -> None:
    calls = {"n": 0}

    async def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise DependencyUnavailableError("temporary")
        return "ok"

    result = await retry_async(flaky, max_attempts=5)
    assert result == "ok"
    assert calls["n"] == 3


async def test_retry_does_not_retry_permanent_error() -> None:
    calls = {"n": 0}

    async def bad() -> str:
        calls["n"] += 1
        raise ValidationError("nope")

    with pytest.raises(ValidationError):
        await retry_async(bad, max_attempts=5)
    assert calls["n"] == 1  # tried once, not retried


async def test_retry_exhausts_and_reraises() -> None:
    async def always_down() -> str:
        raise DependencyTimeoutError("down")

    with pytest.raises(DependencyTimeoutError):
        await retry_async(always_down, max_attempts=2)
