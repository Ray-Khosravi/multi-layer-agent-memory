"""Unit tests for memory-policy decision schemas."""

import pytest

from memory.long_term.schema import MemoryType
from memory.policy.schemas import (
    CandidateMemory,
    DecisionOutcome,
    MemoryDecision,
)


@pytest.mark.unit
def test_all_decision_outcomes_present() -> None:
    assert {o.value for o in DecisionOutcome} == {
        "ignore",
        "short_term_only",
        "write_long_term",
        "write_structured",
        "write_both_long_term_and_structured",
        "update_existing",
        "supersede_existing",
        "delete_existing",
        "request_confirmation",
    }


@pytest.mark.unit
def test_candidate_memory_valid() -> None:
    c = CandidateMemory(content="User prefers aisle", memory_type=MemoryType.PREFERENCE)
    assert c.confidence == 0.5
    assert c.task_type.value == "general"


@pytest.mark.unit
def test_writes_long_term_property() -> None:
    for outcome in (
        DecisionOutcome.WRITE_LONG_TERM,
        DecisionOutcome.WRITE_BOTH,
        DecisionOutcome.SUPERSEDE_EXISTING,
    ):
        assert MemoryDecision(outcome=outcome).writes_long_term

    assert not MemoryDecision(outcome=DecisionOutcome.IGNORE).writes_long_term
    assert not MemoryDecision(outcome=DecisionOutcome.SHORT_TERM_ONLY).writes_long_term


@pytest.mark.unit
def test_writes_structured_property() -> None:
    assert MemoryDecision(outcome=DecisionOutcome.WRITE_STRUCTURED).writes_structured
    assert MemoryDecision(outcome=DecisionOutcome.WRITE_BOTH).writes_structured
    assert not MemoryDecision(outcome=DecisionOutcome.WRITE_LONG_TERM).writes_structured


@pytest.mark.unit
def test_decision_with_confirmation() -> None:
    c = CandidateMemory(content="AC-123456", memory_type=MemoryType.PREFERENCE)
    d = MemoryDecision(
        outcome=DecisionOutcome.REQUEST_CONFIRMATION,
        candidate=c,
        requires_confirmation=True,
        reason="Loyalty number requires explicit confirmation",
    )
    assert d.requires_confirmation
    assert d.candidate is not None
    assert d.candidate.content == "AC-123456"


@pytest.mark.unit
def test_decision_serialization_roundtrip() -> None:
    d = MemoryDecision(outcome=DecisionOutcome.SHORT_TERM_ONLY, reason="temporary")
    restored = MemoryDecision.model_validate(d.model_dump())
    assert restored.outcome == DecisionOutcome.SHORT_TERM_ONLY
