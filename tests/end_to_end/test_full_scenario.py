"""
Final end-to-end demonstration (Instructions section 26, Phase 22).

The complete spec scenario: state preferences, confirm, recall in a new thread,
correct a preference, apply a temporary override, forget a loyalty number,
enforce user-2 isolation, and recover after a restart. Requires Redis + PG.
"""

import pytest

from core.config import get_settings
from core.exceptions import UserIsolationError
from core.ids import new_thread_id, new_user_id
from persistence.unit_of_work import UnitOfWork

pytestmark = [pytest.mark.e2e, pytest.mark.integration]


async def _send(ctx, user, thread, content):
    return await ctx.conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="r", content=content
    )


@pytest.mark.asyncio
async def test_full_travel_scenario(app_context) -> None:
    ctx = app_context
    user1 = new_user_id()
    thread_a = new_thread_id()

    # --- Session A: state preferences, confirm the seat ---
    first = await _send(
        ctx, user1, thread_a,
        "I prefer aisle seats and quiet non-smoking hotels near public transportation.",
    )
    assert first["pending_confirmations"]  # a confirmation was requested
    await _send(ctx, user1, thread_a, "yes please")

    profile = await ctx.profile_repo.get(user1)
    assert profile is not None
    assert profile.travel_preferences.seat_preference.value == "aisle"

    # --- Loyalty number: confirm then it is saved ---
    await _send(ctx, user1, thread_a, "My Air Canada loyalty ID is AC-123456.")
    await _send(ctx, user1, thread_a, "yes")
    profile = await ctx.profile_repo.get(user1)
    assert profile is not None
    assert profile.loyalty_programs["air_canada"].member_id == "AC-123456"
    assert profile.loyalty_programs["air_canada"].verified is True

    # --- A free-form preference becomes long-term (embedding) memory ---
    await _send(ctx, user1, thread_a, "I always prefer quiet boutique hotels.")

    # --- Session B: new thread recalls preferences ---
    thread_b = new_thread_id()
    session_b = await _send(
        ctx, user1, thread_b, "Plan another trip using my usual preferences."
    )
    assert "aisle" in session_b["response_text"].lower()
    assert len(session_b["retrieved_memories"]) >= 1
    b_user_msgs = [m["content"] for m in session_b["messages"] if m["role"] == "user"]
    assert b_user_msgs == ["Plan another trip using my usual preferences."]

    # --- Correction: from now on, window seats ---
    await _send(ctx, user1, thread_b, "From now on I prefer window seats.")
    profile = await ctx.profile_repo.get(user1)
    assert profile is not None
    assert profile.travel_preferences.seat_preference.value == "window"

    # --- Temporary override: this trip only, aisle (profile stays window) ---
    await _send(ctx, user1, thread_b, "For this trip only, use an aisle seat.")
    profile = await ctx.profile_repo.get(user1)
    assert profile is not None
    assert profile.travel_preferences.seat_preference.value == "window"

    # --- Forget the loyalty number ---
    await _send(ctx, user1, thread_b, "Forget my airline loyalty number.")
    profile = await ctx.profile_repo.get(user1)
    assert profile is not None
    assert profile.loyalty_programs == {}

    # --- User 2 isolation ---
    user2 = new_user_id()
    results = await ctx.memory_repo.retrieve_ranked(
        query="aisle seats hotels", user_id=user2, k=10
    )
    assert results == []  # user2 sees none of user1's memories
    with pytest.raises(UserIsolationError):
        await ctx.conversation_service.get_state(user_id=user2, thread_id=thread_b)

    # --- Audit trail exists in PostgreSQL ---
    async with UnitOfWork(ctx.db.sessionmaker) as uow:
        events = await uow.memory_audit.for_user(user1)
    assert len(events) >= 1

    # --- Restart recovery: a fresh context over the same Redis/PG ---
    from apps.api.context import build_app_context

    restarted = await build_app_context(
        get_settings(), namespace=ctx._namespace
    )
    try:
        state = await restarted.conversation_service.get_state(
            user_id=user1, thread_id=thread_b
        )
        assert state is not None  # short-term checkpoint survived
        restored_profile = await restarted.profile_repo.get(user1)
        assert restored_profile is not None
        assert restored_profile.travel_preferences.seat_preference.value == "window"
    finally:
        await restarted.aclose(drop_data=False)
