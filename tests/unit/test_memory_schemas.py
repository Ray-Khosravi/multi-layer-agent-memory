"""Unit tests for long-term memory schema, enums, and helpers."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from memory.long_term.schema import (
    RETRIEVABLE_STATUSES,
    LongTermMemory,
    MemoryStatus,
    MemoryType,
    TaskType,
    compute_content_hash,
    normalize_content,
)


@pytest.mark.unit
def test_valid_memory_minimal() -> None:
    mem = LongTermMemory(
        user_id="usr_1", content="User prefers aisle seats", memory_type=MemoryType.PREFERENCE
    )
    assert mem.user_id == "usr_1"
    assert mem.status == MemoryStatus.ACTIVE
    assert mem.memory_id.startswith("mem_")
    assert mem.version == 1


@pytest.mark.unit
def test_content_hash_is_backfilled() -> None:
    mem = LongTermMemory(user_id="u", content="Hello World", memory_type=MemoryType.EPISODIC)
    assert mem.content_hash == compute_content_hash("Hello World")


@pytest.mark.unit
def test_normalize_collapses_whitespace_and_case() -> None:
    assert normalize_content("  I  Prefer   Aisle ") == "i prefer aisle"


@pytest.mark.unit
def test_equal_content_hashes_match_regardless_of_case_space() -> None:
    assert compute_content_hash("I prefer  Aisle seats ") == compute_content_hash(
        "i prefer aisle seats"
    )


@pytest.mark.unit
def test_empty_content_is_rejected() -> None:
    with pytest.raises(ValidationError):
        LongTermMemory(user_id="u", content="", memory_type=MemoryType.PREFERENCE)


@pytest.mark.unit
def test_confidence_out_of_range_rejected() -> None:
    with pytest.raises(ValidationError):
        LongTermMemory(user_id="u", content="x", memory_type=MemoryType.PREFERENCE, confidence=1.5)


@pytest.mark.unit
def test_is_retrievable_only_for_active() -> None:
    active = LongTermMemory(user_id="u", content="x", memory_type=MemoryType.PREFERENCE)
    assert active.is_retrievable()
    active.status = MemoryStatus.SUPERSEDED
    assert not active.is_retrievable()


@pytest.mark.unit
def test_retrievable_statuses_is_active_only() -> None:
    assert RETRIEVABLE_STATUSES == frozenset({MemoryStatus.ACTIVE})


@pytest.mark.unit
def test_is_expired() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    past = LongTermMemory(
        user_id="u",
        content="x",
        memory_type=MemoryType.CONSTRAINT,
        expires_at=now - timedelta(days=1),
    )
    future = LongTermMemory(
        user_id="u",
        content="x",
        memory_type=MemoryType.CONSTRAINT,
        expires_at=now + timedelta(days=1),
    )
    assert past.is_expired(now=now)
    assert not future.is_expired(now=now)


@pytest.mark.unit
def test_no_expiry_is_never_expired() -> None:
    mem = LongTermMemory(user_id="u", content="x", memory_type=MemoryType.PREFERENCE)
    assert not mem.is_expired()


@pytest.mark.unit
def test_serialization_roundtrip() -> None:
    mem = LongTermMemory(
        user_id="u", content="x", memory_type=MemoryType.FEEDBACK, task_type=TaskType.HOTEL_SEARCH
    )
    dumped = mem.model_dump()
    restored = LongTermMemory.model_validate(dumped)
    assert restored.memory_id == mem.memory_id
    assert restored.task_type == TaskType.HOTEL_SEARCH


@pytest.mark.unit
def test_all_memory_types_present() -> None:
    assert {t.value for t in MemoryType} == {
        "preference",
        "episodic",
        "conversation_summary",
        "tool_observation",
        "decision",
        "feedback",
        "constraint",
        "travel_history",
    }
