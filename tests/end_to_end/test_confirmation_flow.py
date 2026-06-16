"""
End-to-end confirmation flow (Instructions Phase 13 acceptance).

A loyalty number is only written to the structured profile after the user
explicitly confirms. Covers confirm, reject, change-before-confirm, and that a
duplicate "yes" has no further effect.

Requires a live Redis Stack.
"""

import pytest

from core.ids import new_thread_id, new_user_id

pytestmark = [pytest.mark.e2e, pytest.mark.integration]

LOYALTY_MESSAGE = "My Air Canada loyalty ID is AC-123456."


async def _profile(service, user_id: str):
    # The conversation service does not expose the profile repo directly, so we
    # read it back through a fresh send that loads it into state.
    thread = new_thread_id()
    service._threads.append(thread)
    state = await service.send_message(
        user_id=user_id, thread_id=thread, request_id="probe", content="hi"
    )
    return state["structured_profile"]


async def test_loyalty_saved_only_after_confirmation(conversation_service) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    # Turn 1: user states the loyalty number -> assistant asks to confirm.
    first = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r1", content=LOYALTY_MESSAGE
    )
    assert "AC-123456" in first["response_text"]
    assert first["pending_confirmations"]  # a confirmation is pending
    # Not yet written to the profile.
    assert "air_canada" not in first["structured_profile"]["loyalty_programs"]

    # Turn 2: user confirms -> now it is saved.
    second = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="yes please"
    )
    assert not second["pending_confirmations"]
    profile = await _profile(conversation_service, user)
    assert profile["loyalty_programs"]["air_canada"]["member_id"] == "AC-123456"
    assert profile["loyalty_programs"]["air_canada"]["verified"] is True


async def test_loyalty_not_saved_when_rejected(conversation_service) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r1", content=LOYALTY_MESSAGE
    )
    rejected = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="no thanks"
    )
    assert not rejected["pending_confirmations"]
    profile = await _profile(conversation_service, user)
    assert "air_canada" not in profile["loyalty_programs"]


async def test_change_before_confirmation(conversation_service) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r1", content=LOYALTY_MESSAGE
    )
    # User changes the value before confirming.
    changed = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="actually it's AC-999999"
    )
    assert changed["pending_confirmations"]  # still pending, with the new value
    # Confirm the new value.
    await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r3", content="yes"
    )
    profile = await _profile(conversation_service, user)
    assert profile["loyalty_programs"]["air_canada"]["member_id"] == "AC-999999"


async def test_duplicate_confirmation_has_no_extra_effect(conversation_service) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r1", content=LOYALTY_MESSAGE
    )
    await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="yes"
    )
    profile_after_first = await _profile(conversation_service, user)
    version_after_first = profile_after_first["version"]

    # A second "yes" with no pending confirmation must not change the profile.
    second = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r3", content="yes"
    )
    assert not second["pending_confirmations"]
    profile_after_second = await _profile(conversation_service, user)
    assert profile_after_second["version"] == version_after_first
