"""Unit tests for the context assembler (Phase 9). Pure, no infrastructure."""

import pytest

from agent.services.context_assembler import ContextAssembler
from memory.long_term.reranking import ScoredMemory
from memory.long_term.schema import LongTermMemory, MemoryType
from memory.structured.schemas import (
    LoyaltyProgram,
    SeatPreference,
    TravelPreferences,
    UserProfile,
)


def _scored(content: str, *, confidence: float = 0.9, score: float = 0.9) -> ScoredMemory:
    memory = LongTermMemory(
        user_id="A", content=content, memory_type=MemoryType.PREFERENCE, confidence=confidence
    )
    return ScoredMemory(memory=memory, similarity=score, score=score)


@pytest.fixture
def profile() -> UserProfile:
    return UserProfile(
        user_id="A",
        travel_preferences=TravelPreferences(
            seat_preference=SeatPreference.AISLE, avoid_red_eye=True
        ),
        loyalty_programs={"air_canada": LoyaltyProgram(member_id="AC-123456")},
    )


@pytest.mark.unit
def test_structured_and_memories_are_separate_sections(profile: UserProfile) -> None:
    assembler = ContextAssembler(max_tokens=1500, max_memories=10)
    ctx = assembler.assemble(
        profile=profile,
        memories=[_scored("User generally chooses quiet hotels")],
    )
    assert "CONFIRMED STRUCTURED PREFERENCES" in ctx.text
    assert "RELEVANT LONG-TERM MEMORIES" in ctx.text
    # Structured section comes before the inferred-memory section.
    assert ctx.text.index("CONFIRMED STRUCTURED") < ctx.text.index("RELEVANT LONG-TERM")


@pytest.mark.unit
def test_memories_carry_type_and_confidence_labels(profile: UserProfile) -> None:
    assembler = ContextAssembler()
    ctx = assembler.assemble(
        profile=profile,
        memories=[_scored("User generally chooses quiet hotels", confidence=0.94)],
    )
    assert "[preference, confidence=0.94]" in ctx.text


@pytest.mark.unit
def test_no_raw_redis_metadata_leaks(profile: UserProfile) -> None:
    assembler = ContextAssembler()
    scored = _scored("User rejected a hotel far from public transport")
    ctx = assembler.assemble(profile=profile, memories=[scored])
    # The memory_id and any key/embedding internals must not appear.
    assert scored.memory.memory_id not in ctx.text
    assert "mem_" not in ctx.text
    assert "embedding" not in ctx.text
    assert "memory_id" not in ctx.text


@pytest.mark.unit
def test_loyalty_number_is_masked(profile: UserProfile) -> None:
    assembler = ContextAssembler()
    ctx = assembler.assemble(profile=profile, memories=[])
    assert "AC-123456" not in ctx.text
    assert "AC***56" in ctx.text


@pytest.mark.unit
def test_context_stays_within_token_budget() -> None:
    assembler = ContextAssembler(max_tokens=80, max_memories=50)
    many = [_scored(f"Memory number {i} about travel preferences") for i in range(50)]
    ctx = assembler.assemble(profile=None, memories=many)
    assert ctx.approx_tokens <= 80
    assert len(ctx.trimmed_memory_ids) > 0  # some memories were trimmed


@pytest.mark.unit
def test_max_memories_limit_respected() -> None:
    assembler = ContextAssembler(max_tokens=100000, max_memories=3)
    many = [_scored(f"Memory {i}") for i in range(10)]
    ctx = assembler.assemble(profile=None, memories=many)
    assert len(ctx.included_memory_ids) == 3
    assert len(ctx.trimmed_memory_ids) == 7


@pytest.mark.unit
def test_recent_messages_and_tool_results_included(profile: UserProfile) -> None:
    assembler = ContextAssembler()
    ctx = assembler.assemble(
        profile=profile,
        memories=[],
        recent_messages=[{"role": "user", "content": "Plan a trip to Rome"}],
        current_task="Plan a business trip to Rome",
        tool_results="No search has been executed yet.",
    )
    assert "CURRENT TASK" in ctx.text
    assert "Plan a business trip to Rome" in ctx.text
    assert "CURRENT SESSION" in ctx.text
    assert "Plan a trip to Rome" in ctx.text
    assert "TOOL RESULTS" in ctx.text
