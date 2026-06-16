"""
Deterministic memory-decision engine (Instructions section 8, Phase 3).

Given a user message (plus any existing memories), this engine decides what to
remember and where, using only rules — no LLM. The output is a list of
MemoryDecision objects because one message can trigger several decisions (e.g.
write a long-term memory AND request confirmation for the structured profile).

Decision priority (first matching branch wins):
  1. Deletion request          → delete_existing
  2. Loyalty number present    → request_confirmation (structured)
  3. Seat preference present   → temporary / supersede / persistent / ambiguous
  4. Other preference wording  → long-term (inferred) or short-term if temporary
  5. Temporal/search constraint→ short_term_only
  6. Nothing memorable         → ignore

This is the explicit, beginner-readable prototype the spec asks for. Phase 13
layers LLM-assisted extraction on top without changing these outcomes.
"""

from memory.long_term.schema import LongTermMemory, MemoryType, TaskType
from memory.policy.confirmation import requires_confirmation
from memory.policy.contradiction import detect_contradiction
from memory.policy.extraction import ExtractedSignals, extract_signals
from memory.policy.schemas import (
    CandidateMemory,
    DecisionOutcome,
    MemoryDecision,
)

_SEAT_STRUCTURED_PATH = "travel_preferences.seat_preference"


class DecisionEngine:
    """Rule-based memory policy. Stateless; safe to share across requests."""

    def __init__(self, *, default_ttl_days: int = 365) -> None:
        self._default_ttl_days = default_ttl_days

    def decide(
        self,
        *,
        message: str,
        existing_memories: list[LongTermMemory] | None = None,
    ) -> list[MemoryDecision]:
        existing = existing_memories or []
        signals = extract_signals(message)

        if signals.is_deletion:
            return [self._deletion_decision(signals)]

        if signals.loyalty_ids:
            return [self._loyalty_decision(signals)]

        if signals.seat_preference is not None:
            return self._seat_decisions(message, signals, existing)

        if signals.is_persistent or signals.is_correction:
            return [self._generic_preference_decision(message, signals)]

        if signals.has_temporal_constraint or signals.is_temporary:
            return [
                MemoryDecision(
                    outcome=DecisionOutcome.SHORT_TERM_ONLY,
                    reason="Temporary trip constraint relevant only to this conversation.",
                )
            ]

        return [
            MemoryDecision(
                outcome=DecisionOutcome.IGNORE,
                reason="No durable or memorable information detected.",
            )
        ]

    # --- Branch builders ---------------------------------------------------
    def _deletion_decision(self, signals: ExtractedSignals) -> MemoryDecision:
        if signals.mentions_loyalty:
            candidate = CandidateMemory(
                content="Delete saved loyalty number",
                memory_type=MemoryType.PREFERENCE,
                structured_path="loyalty_programs",
            )
            return MemoryDecision(
                outcome=DecisionOutcome.DELETE_EXISTING,
                candidate=candidate,
                reason="User explicitly asked to forget their loyalty number.",
            )
        return MemoryDecision(
            outcome=DecisionOutcome.DELETE_EXISTING,
            reason="User explicitly requested deletion.",
        )

    def _loyalty_decision(self, signals: ExtractedSignals) -> MemoryDecision:
        member_id = signals.loyalty_ids[0]
        program = signals.loyalty_program or "unknown"
        candidate = CandidateMemory(
            content=f"Loyalty number {member_id} for {program}",
            memory_type=MemoryType.PREFERENCE,
            task_type=TaskType.FLIGHT_SEARCH,
            confidence=0.99,
            importance=0.7,
            structured_path=f"loyalty_programs.{program}",
            structured_value=member_id,
        )
        return MemoryDecision(
            outcome=DecisionOutcome.REQUEST_CONFIRMATION,
            candidate=candidate,
            requires_confirmation=True,
            reason="Loyalty numbers are sensitive and require explicit confirmation.",
            ttl_days=self._default_ttl_days,
        )

    def _seat_decisions(
        self,
        message: str,
        signals: ExtractedSignals,
        existing: list[LongTermMemory],
    ) -> list[MemoryDecision]:
        assert signals.seat_preference is not None  # guarded by caller
        seat = signals.seat_preference
        content = f"User prefers {seat.value} seats"

        def _candidate(confidence: float) -> CandidateMemory:
            return CandidateMemory(
                content=content,
                memory_type=MemoryType.PREFERENCE,
                task_type=TaskType.FLIGHT_SEARCH,
                confidence=confidence,
                importance=0.6,
                structured_path=_SEAT_STRUCTURED_PATH,
                structured_value=seat.value,
            )

        # Temporary override must never touch the durable profile (example D).
        if signals.is_temporary:
            return [
                MemoryDecision(
                    outcome=DecisionOutcome.SHORT_TERM_ONLY,
                    candidate=_candidate(0.9),
                    reason="Seat preference scoped to this trip only; not persisted.",
                )
            ]

        # The seat preference HAS a structured field, so it lives ONLY in the
        # structured profile — never duplicated into long-term/embedding memory.
        contradicted = detect_contradiction(message, existing)

        # Correction or directive ("from now on" / "I now prefer") → write the
        # structured field directly; the user stated an explicit, confirmed change.
        if signals.is_correction or contradicted is not None or signals.is_directive:
            return [
                MemoryDecision(
                    outcome=DecisionOutcome.WRITE_STRUCTURED,
                    candidate=_candidate(0.9),
                    reason="Seat preference written directly to the structured profile.",
                )
            ]

        # Habit ("I always prefer aisle") or ambiguous ("I want a window seat")
        # → confirm before writing the structured field. Nothing is inferred into
        # long-term memory, because seat is a structured-only dimension.
        confidence = 0.8 if signals.is_persistent else 0.5
        needs_confirm = requires_confirmation(
            structured_path=_SEAT_STRUCTURED_PATH,
            is_directive=False,
            is_correction=False,
        )
        return [
            MemoryDecision(
                outcome=DecisionOutcome.REQUEST_CONFIRMATION,
                candidate=_candidate(confidence),
                requires_confirmation=needs_confirm,
                reason="Confirm before saving this seat preference to the structured profile.",
            )
        ]

    def _generic_preference_decision(
        self, message: str, signals: ExtractedSignals
    ) -> MemoryDecision:
        # A persistent/correction preference that isn't the seat dimension
        # (e.g. hotels). Store as inferred long-term memory; structured mapping
        # for these dimensions is added in later phases.
        if signals.is_temporary:
            return MemoryDecision(
                outcome=DecisionOutcome.SHORT_TERM_ONLY,
                reason="Temporary preference for this conversation only.",
            )
        confidence = 0.8 if signals.is_persistent else 0.5
        candidate = CandidateMemory(
            content=message.strip(),
            memory_type=MemoryType.PREFERENCE,
            confidence=confidence,
            importance=0.5,
        )
        return MemoryDecision(
            outcome=DecisionOutcome.WRITE_LONG_TERM,
            candidate=candidate,
            reason="Preference stored as long-term memory.",
            ttl_days=self._default_ttl_days,
        )
