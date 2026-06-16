"""
End-to-end cross-session scenario (Instructions Phase 10 acceptance).

Session 1 states preferences in one thread. Session 2, in a NEW thread, asks the
assistant to plan using "usual preferences". The assistant must:
  * start a fresh short-term conversation (Session 1's raw messages not reused),
  * load the structured profile,
  * retrieve the long-term preference,
  * produce a personalized response.

Requires a live Redis Stack.
"""

import pytest

from core.ids import new_thread_id, new_user_id

pytestmark = [pytest.mark.e2e, pytest.mark.integration]


@pytest.mark.asyncio
async def test_new_thread_recalls_preferences(conversation_service) -> None:
    user = new_user_id()
    thread_a = new_thread_id()
    thread_b = new_thread_id()
    conversation_service._threads.extend([thread_a, thread_b])

    # --- Session 1: a structured seat preference + a free-form long-term one ---
    await conversation_service.send_message(
        user_id=user, thread_id=thread_a, request_id="s1a",
        content="From now on I prefer aisle seats.",
    )
    freeform = "I always prefer quiet boutique hotels."
    await conversation_service.send_message(
        user_id=user, thread_id=thread_a, request_id="s1b", content=freeform
    )

    # --- Session 2: new thread, recall preferences ---
    session2 = await conversation_service.send_message(
        user_id=user,
        thread_id=thread_b,
        request_id="s2",
        content="Plan another trip using my usual preferences.",
    )

    # Structured profile is loaded for the user.
    assert session2["structured_profile"]["user_id"] == user
    # The free-form preference was retrieved from long-term (embedding) memory.
    assert len(session2["retrieved_memories"]) >= 1
    # The structured seat preference personalizes the response.
    assert "aisle" in session2["response_text"].lower()

    # Session 2's short-term transcript does NOT reuse Session 1's raw messages.
    session2_user_messages = [m["content"] for m in session2["messages"] if m["role"] == "user"]
    assert freeform not in session2_user_messages
    assert session2_user_messages == ["Plan another trip using my usual preferences."]


@pytest.mark.asyncio
async def test_threads_are_isolated_per_session(conversation_service) -> None:
    user = new_user_id()
    thread_a = new_thread_id()
    thread_b = new_thread_id()
    conversation_service._threads.extend([thread_a, thread_b])

    await conversation_service.send_message(
        user_id=user, thread_id=thread_a, request_id="a", content="Only in thread A"
    )
    state_b = await conversation_service.get_state(user_id=user, thread_id=thread_b)
    assert state_b is None  # thread B has no conversation yet
