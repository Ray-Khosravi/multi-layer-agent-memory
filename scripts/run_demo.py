"""
Narrated end-to-end demonstration (Instructions section 26/22).

Runs the full spec scenario against an in-process stack (Redis + PostgreSQL must
be up: `docker compose up -d redis postgres`) and prints a ✓ for each verified
claim. Cleans up its namespaced data on exit.

Run:  uv run python scripts/run_demo.py
"""

import asyncio
import sys
import uuid
from pathlib import Path

# Allow `python scripts/run_demo.py` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apps.api.context import build_app_context
from core.config import get_settings
from core.exceptions import UserIsolationError
from core.ids import new_thread_id, new_user_id
from persistence.unit_of_work import UnitOfWork


def ok(message: str) -> None:
    print(f"  [OK] {message}")


async def _send(ctx, user, thread, content):
    print(f"\n[{thread[:12]}] user: {content}")
    state = await ctx.conversation_service.send_message(
        user_id=user, thread_id=thread, request_id="demo", content=content
    )
    print(f"[{thread[:12]}] assistant: {state.get('response_text')}")
    return state


async def main() -> None:
    namespace = f"demo:{uuid.uuid4().hex[:8]}:"
    ctx = await build_app_context(get_settings(), namespace=namespace)
    user1 = new_user_id()
    thread_a = new_thread_id()
    try:
        print("\n=== User 1, Session A: state preferences ===")
        first = await _send(
            ctx, user1, thread_a,
            "I prefer aisle seats and quiet non-smoking hotels near public transportation.",
        )
        assert first["pending_confirmations"]
        ok("confirmation requested for the seat preference")
        await _send(ctx, user1, thread_a, "yes please")
        profile = await ctx.profile_repo.get(user1)
        assert profile and profile.travel_preferences.seat_preference.value == "aisle"
        ok("structured profile updated: seat = aisle")

        print("\n=== Loyalty number (confirm before saving) ===")
        await _send(ctx, user1, thread_a, "My Air Canada loyalty ID is AC-123456.")
        await _send(ctx, user1, thread_a, "yes")
        profile = await ctx.profile_repo.get(user1)
        assert profile and profile.loyalty_programs["air_canada"].member_id == "AC-123456"
        ok("loyalty number saved and verified after confirmation")

        print("\n=== User 1, Session B: new thread recalls preferences ===")
        thread_b = new_thread_id()
        session_b = await _send(
            ctx, user1, thread_b, "Plan another trip using my usual preferences."
        )
        assert "aisle" in session_b["response_text"].lower()
        assert len(session_b["retrieved_memories"]) >= 1
        b_msgs = [m["content"] for m in session_b["messages"] if m["role"] == "user"]
        assert b_msgs == ["Plan another trip using my usual preferences."]
        ok("new thread; profile loaded; long-term recalled; Session A not reused")

        print("\n=== Correction: from now on, window seats ===")
        await _send(ctx, user1, thread_b, "From now on I prefer window seats.")
        profile = await ctx.profile_repo.get(user1)
        assert profile and profile.travel_preferences.seat_preference.value == "window"
        ok("seat preference superseded: now window")

        print("\n=== Temporary override (profile must stay window) ===")
        await _send(ctx, user1, thread_b, "For this trip only, use an aisle seat.")
        profile = await ctx.profile_repo.get(user1)
        assert profile and profile.travel_preferences.seat_preference.value == "window"
        ok("temporary override did not change the permanent preference")

        print("\n=== Forget the loyalty number ===")
        await _send(ctx, user1, thread_b, "Forget my airline loyalty number.")
        profile = await ctx.profile_repo.get(user1)
        assert profile and profile.loyalty_programs == {}
        ok("loyalty number removed from the profile")

        print("\n=== User 2 isolation ===")
        user2 = new_user_id()
        results = await ctx.memory_repo.retrieve_ranked(
            query="aisle seats hotels", user_id=user2, k=10
        )
        assert results == []
        try:
            await ctx.conversation_service.get_state(user_id=user2, thread_id=thread_b)
            raise AssertionError("user2 should not access user1's thread")
        except UserIsolationError:
            pass
        ok("user 2 cannot access user 1's memories or thread")

        print("\n=== Audit trail (PostgreSQL) ===")
        async with UnitOfWork(ctx.db.sessionmaker) as uow:
            events = await uow.memory_audit.for_user(user1)
        assert len(events) >= 1
        ok(f"{len(events)} audit events recorded for user 1")

        print("\n=== Restart recovery ===")
        restarted = await build_app_context(get_settings(), namespace=namespace)
        try:
            state = await restarted.conversation_service.get_state(
                user_id=user1, thread_id=thread_b
            )
            assert state is not None
            restored = await restarted.profile_repo.get(user1)
            assert restored and restored.travel_preferences.seat_preference.value == "window"
            ok("short-term checkpoint and structured profile survived restart")
        finally:
            await restarted.aclose(drop_data=False)

        print("\nAll demonstration steps passed.")
    finally:
        async for key in ctx.redis_client.scan_iter(match=f"{namespace}*"):
            await ctx.redis_client.delete(key)
        await ctx.aclose(drop_data=True)


if __name__ == "__main__":
    asyncio.run(main())
