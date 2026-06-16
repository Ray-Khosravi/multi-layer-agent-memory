"""Unit tests for the deterministic memory-decision engine (Phase 3).

Covers the acceptance cases from Instructions Phase 3 plus the worked examples
A through E from section 8. No infrastructure or LLM is involved.
"""

import pytest

from memory.policy.decision_engine import DecisionEngine
from memory.policy.schemas import DecisionOutcome


@pytest.fixture
def engine() -> DecisionEngine:
    return DecisionEngine(default_ttl_days=365)


def _outcomes(decisions: list) -> set[DecisionOutcome]:
    return {d.outcome for d in decisions}


# --- Section 8 worked examples --------------------------------------------
@pytest.mark.unit
def test_example_a_search_is_short_term(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="Search flights for tomorrow morning.")
    assert _outcomes(decisions) == {DecisionOutcome.SHORT_TERM_ONLY}


@pytest.mark.unit
def test_example_b_always_aisle_confirms_structured_only(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="I always prefer aisle seats.")
    # Seat maps to a structured field, so it is confirmed into the profile only —
    # never duplicated into long-term/embedding memory.
    assert _outcomes(decisions) == {DecisionOutcome.REQUEST_CONFIRMATION}
    confirm = decisions[0]
    assert confirm.requires_confirmation is True
    assert confirm.candidate is not None
    assert confirm.candidate.structured_path == "travel_preferences.seat_preference"


@pytest.mark.unit
def test_example_c_loyalty_requires_confirmation(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="My Air Canada loyalty ID is AC-123456.")
    assert _outcomes(decisions) == {DecisionOutcome.REQUEST_CONFIRMATION}
    d = decisions[0]
    assert d.requires_confirmation is True
    assert d.candidate is not None
    assert d.candidate.structured_value == "AC-123456"
    assert d.candidate.structured_path == "loyalty_programs.air_canada"


@pytest.mark.unit
def test_example_d_for_this_trip_only_is_short_term(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="For this trip only, I want a window seat.")
    assert _outcomes(decisions) == {DecisionOutcome.SHORT_TERM_ONLY}


@pytest.mark.unit
def test_example_e_from_now_on_writes_structured(engine: DecisionEngine) -> None:
    # A directive seat change updates the structured field directly. Seat is a
    # structured-only dimension, so there is no long-term memory to supersede.
    decisions = engine.decide(message="From now on I prefer window seats.")
    assert _outcomes(decisions) == {DecisionOutcome.WRITE_STRUCTURED}
    d = decisions[0]
    assert d.candidate is not None
    assert d.candidate.structured_value == "window"
    assert d.candidate.structured_path == "travel_preferences.seat_preference"


# --- Acceptance categories -------------------------------------------------
@pytest.mark.unit
def test_temporary_preference(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="Just this once, give me a middle seat.")
    assert _outcomes(decisions) == {DecisionOutcome.SHORT_TERM_ONLY}


@pytest.mark.unit
def test_persistent_seat_preference_confirms_structured(engine: DecisionEngine) -> None:
    # A habitual seat preference asks for confirmation into the structured field.
    decisions = engine.decide(message="I usually prefer aisle seats.")
    assert _outcomes(decisions) == {DecisionOutcome.REQUEST_CONFIRMATION}


@pytest.mark.unit
def test_freeform_preference_is_long_term_only(engine: DecisionEngine) -> None:
    # No structured field for meals → inferred long-term (embedding) memory only.
    decisions = engine.decide(message="I always prefer vegetarian meals.")
    assert _outcomes(decisions) == {DecisionOutcome.WRITE_LONG_TERM}
    assert decisions[0].candidate is not None
    assert decisions[0].candidate.structured_path is None


@pytest.mark.unit
def test_exact_fact_loyalty_number(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="My member number is UA-998877.")
    assert decisions[0].outcome == DecisionOutcome.REQUEST_CONFIRMATION
    assert decisions[0].candidate is not None
    assert decisions[0].candidate.structured_value == "UA-998877"


@pytest.mark.unit
def test_correction_updates_structured(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="I changed my mind; I now prefer aisle seats.")
    # A correction rewrites the structured field directly.
    assert _outcomes(decisions) == {DecisionOutcome.WRITE_STRUCTURED}
    assert decisions[0].candidate is not None
    assert decisions[0].candidate.structured_value == "aisle"


@pytest.mark.unit
def test_deletion_request(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="Please forget my saved preferences.")
    assert decisions[0].outcome == DecisionOutcome.DELETE_EXISTING


@pytest.mark.unit
def test_deletion_of_loyalty_targets_structured(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="Forget my airline loyalty number.")
    d = decisions[0]
    assert d.outcome == DecisionOutcome.DELETE_EXISTING
    assert d.candidate is not None
    assert d.candidate.structured_path == "loyalty_programs"


@pytest.mark.unit
def test_ambiguous_seat_statement_requests_confirmation(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="I want an aisle seat.")
    assert decisions[0].outcome == DecisionOutcome.REQUEST_CONFIRMATION
    assert decisions[0].candidate is not None
    assert decisions[0].candidate.confidence == 0.5


@pytest.mark.unit
def test_confirmation_requirement_for_habit(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="I always prefer aisle seats.")
    confirm = next(d for d in decisions if d.outcome == DecisionOutcome.REQUEST_CONFIRMATION)
    assert confirm.requires_confirmation is True


@pytest.mark.unit
def test_directive_does_not_require_confirmation_for_structured(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="From now on I prefer window seats.")
    # Directive path → structured write only, no confirmation needed.
    outcomes = _outcomes(decisions)
    assert DecisionOutcome.WRITE_STRUCTURED in outcomes
    assert DecisionOutcome.REQUEST_CONFIRMATION not in outcomes


@pytest.mark.unit
def test_nothing_memorable_is_ignored(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="Thanks, that's helpful.")
    assert decisions[0].outcome == DecisionOutcome.IGNORE


@pytest.mark.unit
def test_temporary_overrides_persistent_wording(engine: DecisionEngine) -> None:
    """'for this trip only' must win even if a seat word is present."""
    decisions = engine.decide(message="For this trip only, use an aisle seat.")
    assert _outcomes(decisions) == {DecisionOutcome.SHORT_TERM_ONLY}


@pytest.mark.unit
def test_freeform_long_term_carries_ttl(engine: DecisionEngine) -> None:
    decisions = engine.decide(message="I always prefer vegetarian meals.")
    durable = next(d for d in decisions if d.writes_long_term)
    assert durable.ttl_days == 365


@pytest.mark.unit
def test_directive_seat_is_structured_not_long_term(engine: DecisionEngine) -> None:
    """A directive seat change is structured-only — nothing goes to long-term."""
    decisions = engine.decide(message="From now on I prefer window seats.")
    assert all(not d.writes_long_term for d in decisions)
    assert _outcomes(decisions) == {DecisionOutcome.WRITE_STRUCTURED}
