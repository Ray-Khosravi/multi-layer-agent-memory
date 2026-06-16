"""Unit tests for the confirmation service (Phase 13). Pure, no infrastructure."""

from datetime import UTC, datetime

import pytest

from core.clock import FixedClock
from memory.policy.confirmation import (
    ConfirmationOutcome,
    ConfirmationService,
    PendingConfirmation,
)
from memory.policy.decision_engine import DecisionEngine
from memory.policy.schemas import DecisionOutcome

pytestmark = pytest.mark.unit


@pytest.fixture
def service() -> ConfirmationService:
    return ConfirmationService(clock=FixedClock(datetime(2026, 1, 1, tzinfo=UTC)))


def _loyalty_decision():
    decisions = DecisionEngine().decide(message="My Air Canada loyalty ID is AC-123456.")
    return next(d for d in decisions if d.outcome == DecisionOutcome.REQUEST_CONFIRMATION)


def _pending(service: ConfirmationService) -> PendingConfirmation:
    return service.create_pending(user_id="A", thread_id="t1", decision=_loyalty_decision())


def test_build_prompt_mentions_loyalty_number(service: ConfirmationService) -> None:
    prompt = service.build_prompt(_loyalty_decision())
    assert "AC-123456" in prompt
    assert "loyalty number" in prompt.lower()


def test_create_pending_wraps_loyalty_value(service: ConfirmationService) -> None:
    pending = _pending(service)
    assert pending.structured_path == "loyalty_programs.air_canada"
    assert pending.structured_value == {"member_id": "AC-123456", "verified": True}


def test_interpret_confirm(service: ConfirmationService) -> None:
    pending = _pending(service)
    assert service.interpret_reply("yes please", pending=pending) == ConfirmationOutcome.CONFIRM


def test_interpret_reject(service: ConfirmationService) -> None:
    pending = _pending(service)
    assert service.interpret_reply("no thanks", pending=pending) == ConfirmationOutcome.REJECT


def test_interpret_changed_with_new_id(service: ConfirmationService) -> None:
    pending = _pending(service)
    outcome = service.interpret_reply("actually it's AC-999999", pending=pending)
    assert outcome == ConfirmationOutcome.CHANGED


def test_interpret_unclear(service: ConfirmationService) -> None:
    pending = _pending(service)
    assert (
        service.interpret_reply("what's the weather", pending=pending)
        == ConfirmationOutcome.UNCLEAR
    )


def test_repending_uses_new_value(service: ConfirmationService) -> None:
    pending = _pending(service)
    new_pending = service.repending_from_reply("actually AC-999999", pending)
    assert new_pending.structured_value == {"member_id": "AC-999999", "verified": True}


def test_is_abandoned_after_ttl() -> None:
    clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
    service = ConfirmationService(clock=clock, ttl_seconds=60)
    pending = _pending(service)
    assert not service.is_abandoned(pending)
    clock.advance(seconds=120)
    assert service.is_abandoned(pending)
