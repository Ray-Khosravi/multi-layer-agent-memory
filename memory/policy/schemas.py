"""
Memory-decision schemas (Instructions section 8).

The decision *engine* (Phase 3) produces these objects. Keeping the schema
separate from the engine means tests, the graph, and the API can all reference
the decision shape without importing decision logic.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from memory.long_term.schema import MemoryType, TaskType


class DecisionOutcome(StrEnum):
    """What the policy decided to do with a piece of information."""

    IGNORE = "ignore"
    SHORT_TERM_ONLY = "short_term_only"
    WRITE_LONG_TERM = "write_long_term"
    WRITE_STRUCTURED = "write_structured"
    WRITE_BOTH = "write_both_long_term_and_structured"
    UPDATE_EXISTING = "update_existing"
    SUPERSEDE_EXISTING = "supersede_existing"
    DELETE_EXISTING = "delete_existing"
    REQUEST_CONFIRMATION = "request_confirmation"


class CandidateMemory(BaseModel):
    """A piece of information the system is considering remembering.

    Produced by extraction (rule-based in Phase 3, LLM-assisted in Phase 13)
    and fed to the decision engine.
    """

    model_config = ConfigDict(validate_assignment=True)

    content: str = Field(min_length=1)
    memory_type: MemoryType
    task_type: TaskType = Field(default=TaskType.GENERAL)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    # Free-form structured target, e.g. {"travel_preferences.seat_preference": "aisle"}.
    structured_path: str | None = Field(default=None)
    structured_value: Any = Field(default=None)


class MemoryDecision(BaseModel):
    """The outcome of evaluating a CandidateMemory against current state.

    `requires_confirmation` is surfaced separately from the outcome so the graph
    can branch on it directly. `target_memory_id` names the existing memory to
    update/supersede/delete when the outcome calls for it.
    """

    model_config = ConfigDict(validate_assignment=True)

    outcome: DecisionOutcome
    candidate: CandidateMemory | None = Field(default=None)
    requires_confirmation: bool = Field(default=False)
    target_memory_id: str | None = Field(default=None)
    # Human-readable explanation, used in audit and for explaining to the user.
    reason: str = Field(default="")
    # Optional TTL in days the engine recommends for this memory.
    ttl_days: int | None = Field(default=None)

    @property
    def writes_long_term(self) -> bool:
        return self.outcome in {
            DecisionOutcome.WRITE_LONG_TERM,
            DecisionOutcome.WRITE_BOTH,
            DecisionOutcome.SUPERSEDE_EXISTING,
        }

    @property
    def writes_structured(self) -> bool:
        return self.outcome in {
            DecisionOutcome.WRITE_STRUCTURED,
            DecisionOutcome.WRITE_BOTH,
        }
