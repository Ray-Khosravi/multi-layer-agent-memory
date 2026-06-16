"""
Time abstraction.

Code that needs "now" must call a Clock, never datetime.now() directly. This
keeps timestamps consistent (always timezone-aware UTC) and lets tests inject a
frozen clock instead of patching the datetime module globally.
"""

from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    """Anything that can report the current time."""

    def now(self) -> datetime:
        """Return the current time as a timezone-aware UTC datetime."""
        ...


class SystemClock:
    """Real wall-clock time, always UTC and timezone-aware."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """
    A clock frozen at a fixed instant, for deterministic tests.

    Example:
        clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
        assert clock.now() == datetime(2026, 1, 1, tzinfo=UTC)
    """

    def __init__(self, fixed: datetime) -> None:
        if fixed.tzinfo is None:
            raise ValueError("FixedClock requires a timezone-aware datetime")
        self._fixed = fixed.astimezone(UTC)

    def now(self) -> datetime:
        return self._fixed

    def advance(self, *, seconds: float) -> None:
        """Move the frozen time forward by the given number of seconds."""
        from datetime import timedelta

        self._fixed = self._fixed + timedelta(seconds=seconds)


# Default process-wide clock. Inject a FixedClock in tests instead of using this.
SYSTEM_CLOCK: SystemClock = SystemClock()


def utc_now() -> datetime:
    """Convenience for non-injected call sites: current UTC time."""
    return SYSTEM_CLOCK.now()


def to_iso(dt: datetime) -> str:
    """Serialize a datetime to an ISO-8601 string in UTC."""
    return dt.astimezone(UTC).isoformat()
