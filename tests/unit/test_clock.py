"""Unit tests for the clock abstraction."""

from datetime import UTC, datetime

import pytest

from core.clock import FixedClock, SystemClock, to_iso, utc_now


@pytest.mark.unit
def test_system_clock_returns_tz_aware_utc() -> None:
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert now.utcoffset() == UTC.utcoffset(None)


@pytest.mark.unit
def test_fixed_clock_is_frozen(fixed_clock: FixedClock) -> None:
    first = fixed_clock.now()
    second = fixed_clock.now()
    assert first == second
    assert first == datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


@pytest.mark.unit
def test_fixed_clock_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FixedClock(datetime(2026, 1, 1, 12, 0, 0))


@pytest.mark.unit
def test_fixed_clock_advance(fixed_clock: FixedClock) -> None:
    start = fixed_clock.now()
    fixed_clock.advance(seconds=90)
    assert (fixed_clock.now() - start).total_seconds() == 90


@pytest.mark.unit
def test_utc_now_is_tz_aware() -> None:
    assert utc_now().tzinfo is not None


@pytest.mark.unit
def test_to_iso_roundtrip(fixed_clock: FixedClock) -> None:
    iso = to_iso(fixed_clock.now())
    assert iso == "2026-01-01T12:00:00+00:00"
