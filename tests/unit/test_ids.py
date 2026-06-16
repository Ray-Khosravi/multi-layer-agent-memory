"""Unit tests for ID generation."""

import pytest

from core.ids import (
    new_audit_id,
    new_execution_id,
    new_memory_id,
    new_request_id,
    new_thread_id,
    new_trip_id,
    new_user_id,
)


@pytest.mark.unit
def test_ids_have_expected_prefixes() -> None:
    assert new_memory_id().startswith("mem_")
    assert new_request_id().startswith("req_")
    assert new_thread_id().startswith("thr_")
    assert new_user_id().startswith("usr_")
    assert new_trip_id().startswith("trip_")
    assert new_audit_id().startswith("aud_")
    assert new_execution_id().startswith("exec_")


@pytest.mark.unit
def test_ids_are_unique() -> None:
    ids = {new_memory_id() for _ in range(1000)}
    assert len(ids) == 1000


@pytest.mark.unit
def test_ulid_ids_are_time_sortable() -> None:
    """ULID-based IDs sort in creation order (later IDs sort after earlier)."""
    first = new_memory_id()
    second = new_memory_id()
    # Strip the prefix; the ULID body is lexicographically time-ordered.
    assert first[4:] <= second[4:]
