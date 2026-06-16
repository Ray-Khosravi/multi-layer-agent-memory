"""
Integration tests for the full conversation graph (Phase 10).

Requires a live Redis Stack. Uses the conversation_service fixture, which wires
all memory layers plus the FakeChatModel.
"""

import pytest

from core.ids import new_thread_id, new_user_id

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_message_flows_through_all_layers(conversation_service) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    state = await conversation_service.send_message(
        user_id=user,
        thread_id=thread,
        request_id="r1",
        content="Plan a trip to Rome",
    )

    # Every layer left its mark on the state.
    assert state["structured_profile"]["user_id"] == user
    assert state["assembled_memory_context"] is not None
    assert state["response_text"]
    assert state["workflow_status"] == "completed"
    # The assistant reply was appended to the transcript.
    assert any(m["role"] == "assistant" for m in state["messages"])


@pytest.mark.asyncio
async def test_freeform_preference_is_persisted_as_long_term_memory(
    conversation_service,
) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    # A free-form preference (no structured field) becomes long-term memory.
    state = await conversation_service.send_message(
        user_id=user,
        thread_id=thread,
        request_id="r1",
        content="I always prefer vegetarian meals",
    )
    outcomes = {c["outcome"] for c in state["candidate_memories"]}
    assert "write_long_term" in outcomes


@pytest.mark.asyncio
async def test_seat_preference_is_structured_not_long_term(
    conversation_service,
) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    # A directive seat change goes straight to the structured profile, with no
    # long-term/embedding duplicate.
    state = await conversation_service.send_message(
        user_id=user,
        thread_id=thread,
        request_id="r1",
        content="From now on, always give me a window seat.",
    )
    outcomes = {c["outcome"] for c in state["candidate_memories"]}
    assert outcomes == {"write_structured"}
    # The structured write applied: a follow-up turn loads the updated profile.
    state2 = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="Thanks."
    )
    assert state2["structured_profile"]["travel_preferences"]["seat_preference"] == "window"


@pytest.mark.asyncio
async def test_same_thread_accumulates_messages(conversation_service) -> None:
    user = new_user_id()
    thread = new_thread_id()
    conversation_service._threads.append(thread)

    await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r1", content="Hello"
    )
    state = await conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="Plan a trip"
    )
    user_messages = [m["content"] for m in state["messages"] if m["role"] == "user"]
    assert user_messages == ["Hello", "Plan a trip"]
