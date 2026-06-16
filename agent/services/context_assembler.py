"""
Context assembly layer (Instructions section 10, Phase 9).

The LLM never sees raw Redis records. This assembler turns the structured
profile, ranked long-term memories, recent messages, and tool results into ONE
bounded, labeled text block. Key guarantees:

  * Confirmed structured facts and inferred long-term memories are in SEPARATE,
    clearly labeled sections, so the model can tell facts from inferences.
  * Long-term memories carry provenance labels ([type, confidence=...]).
  * No raw Redis metadata leaks: memory_id, keys, embeddings, and internal
    metadata dicts are never written into the context.
  * A token budget trims the lowest-priority memories first.
  * Loyalty numbers are masked (PII minimization).
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from memory.long_term.reranking import ScoredMemory
from memory.structured.schemas import CabinClass, SeatPreference, UserProfile


class AssembledContext(BaseModel):
    """The bounded context plus bookkeeping about what was included/trimmed."""

    model_config = ConfigDict(validate_assignment=True)

    text: str
    included_memory_ids: list[str] = Field(default_factory=list)
    trimmed_memory_ids: list[str] = Field(default_factory=list)
    structured_lines: list[str] = Field(default_factory=list)
    approx_tokens: int = 0


def _estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars per token)."""
    return max(1, len(text) // 4)


def _mask(member_id: str) -> str:
    if len(member_id) <= 4:
        return "***"
    return f"{member_id[:2]}***{member_id[-2:]}"


def _format_structured(profile: UserProfile) -> list[str]:
    """Render only the confirmed, non-default profile fields as bullet text."""
    lines: list[str] = []
    travel = profile.travel_preferences
    if travel.seat_preference != SeatPreference.NO_PREFERENCE:
        lines.append(f"Preferred seat: {travel.seat_preference.value}")
    if travel.avoid_red_eye:
        lines.append("Avoid red-eye flights: true")
    if travel.preferred_airlines:
        lines.append(f"Preferred airlines: {', '.join(travel.preferred_airlines)}")
    if travel.cabin_preference != CabinClass.ECONOMY:
        lines.append(f"Cabin: {travel.cabin_preference.value}")
    if travel.meal_preference:
        lines.append(f"Meal: {travel.meal_preference}")

    hotel = profile.hotel_preferences
    if hotel.room_type:
        lines.append(f"Room type: {hotel.room_type}")
    if hotel.noise_preference:
        lines.append(f"Noise preference: {hotel.noise_preference}")
    if hotel.location_preferences:
        lines.append(f"Hotel location: {', '.join(hotel.location_preferences)}")

    for program, info in profile.loyalty_programs.items():
        lines.append(f"Loyalty {program}: {_mask(info.member_id)}")
    return lines


class ContextAssembler:
    """Builds a bounded, labeled context block for the LLM prompt."""

    def __init__(self, *, max_tokens: int = 1500, max_memories: int = 10) -> None:
        self._max_tokens = max_tokens
        self._max_memories = max_memories

    def assemble(
        self,
        *,
        profile: UserProfile | None,
        memories: list[ScoredMemory],
        recent_messages: list[dict[str, Any]] | None = None,
        current_task: str | None = None,
        tool_results: str | None = None,
        max_recent_messages: int = 6,
    ) -> AssembledContext:
        sections: list[str] = []
        included: list[str] = []
        trimmed: list[str] = []

        if current_task:
            sections.append(f"CURRENT TASK\n{current_task}")

        structured_lines: list[str] = []
        if profile is not None:
            structured_lines = _format_structured(profile)
            if structured_lines:
                body = "\n".join(f"- {line}" for line in structured_lines)
                sections.append(f"CONFIRMED STRUCTURED PREFERENCES\n{body}")

        # Long-term memories fill the remaining token budget, highest score first.
        used_tokens = _estimate_tokens("\n\n".join(sections))
        memory_lines: list[str] = []
        for scored in memories:
            memory = scored.memory
            line = (
                f"- [{memory.memory_type.value}, confidence={memory.confidence:.2f}] "
                f"{memory.content}"
            )
            line_tokens = _estimate_tokens(line)
            over_count = len(memory_lines) >= self._max_memories
            over_budget = used_tokens + line_tokens > self._max_tokens
            if over_count or over_budget:
                trimmed.append(memory.memory_id)
                continue
            memory_lines.append(line)
            included.append(memory.memory_id)
            used_tokens += line_tokens
        if memory_lines:
            sections.append("RELEVANT LONG-TERM MEMORIES\n" + "\n".join(memory_lines))

        if recent_messages:
            recent = recent_messages[-max_recent_messages:]
            body = "\n".join(f"- {m.get('role')}: {m.get('content')}" for m in recent)
            sections.append(f"CURRENT SESSION\n{body}")

        if tool_results:
            sections.append(f"TOOL RESULTS\n{tool_results}")

        text = "\n\n".join(sections)
        return AssembledContext(
            text=text,
            included_memory_ids=included,
            trimmed_memory_ids=trimmed,
            structured_lines=structured_lines,
            approx_tokens=_estimate_tokens(text),
        )
