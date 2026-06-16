"""
Integration tests for short-term memory (Phase 6).

Requires a live Redis Stack (`docker compose up -d`). Exercises thread
continuity, isolation between threads and users, and restart recovery.
"""

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from agent.graph.builder import build_short_term_graph
from core.exceptions import UserIsolationError
from core.ids import new_thread_id, new_user_id
from memory.short_term.redis_checkpointer import (
    ThreadOwnershipRegistry,
    build_checkpointer,
)
from memory.short_term.service import ShortTermMemoryService

pytestmark = pytest.mark.integration

REDIS_URL = "redis://localhost:6379"
TTL_SECONDS = 3600


@pytest_asyncio.fixture
async def short_term(redis_client: Redis) -> AsyncIterator[ShortTermMemoryService]:
    checkpointer = await build_checkpointer(redis_url=REDIS_URL, ttl_seconds=TTL_SECONDS)
    ownership = ThreadOwnershipRegistry(redis_client, ttl_seconds=TTL_SECONDS)
    graph = build_short_term_graph(checkpointer)
    service = ShortTermMemoryService(graph, ownership)
    service._created_threads = []  # type: ignore[attr-defined]
    yield service
    for thread_id in service._created_threads:  # type: ignore[attr-defined]
        try:
            await checkpointer.adelete_thread(thread_id)
        except Exception:
            pass
        await ownership.release(thread_id)


def _track(service: ShortTermMemoryService, thread_id: str) -> str:
    service._created_threads.append(thread_id)  # type: ignore[attr-defined]
    return thread_id


@pytest.mark.asyncio
async def test_same_thread_restores_messages(short_term: ShortTermMemoryService) -> None:
    user = new_user_id()
    thread = _track(short_term, new_thread_id())

    await short_term.send_message(user_id=user, thread_id=thread, request_id="r1", content="Hello")
    await short_term.send_message(
        user_id=user, thread_id=thread, request_id="r2", content="Plan a trip"
    )

    state = await short_term.get_state(user_id=user, thread_id=thread)
    assert state is not None
    # Two user messages + two assistant replies accumulated in order.
    contents = [m["content"] for m in state["messages"]]
    assert contents[0] == "Hello"
    assert contents[2] == "Plan a trip"
    assert sum(1 for m in state["messages"] if m["role"] == "user") == 2


@pytest.mark.asyncio
async def test_different_thread_does_not_share_state(
    short_term: ShortTermMemoryService,
) -> None:
    user = new_user_id()
    thread_a = _track(short_term, new_thread_id())
    thread_b = _track(short_term, new_thread_id())

    await short_term.send_message(
        user_id=user, thread_id=thread_a, request_id="r1", content="Only in A"
    )

    state_b = await short_term.get_state(user_id=user, thread_id=thread_b)
    assert state_b is None  # thread B never received a message


@pytest.mark.asyncio
async def test_same_user_owns_multiple_threads(
    short_term: ShortTermMemoryService,
) -> None:
    user = new_user_id()
    thread_a = _track(short_term, new_thread_id())
    thread_b = _track(short_term, new_thread_id())

    await short_term.send_message(
        user_id=user, thread_id=thread_a, request_id="r1", content="A message"
    )
    await short_term.send_message(
        user_id=user, thread_id=thread_b, request_id="r2", content="B message"
    )

    state_a = await short_term.get_state(user_id=user, thread_id=thread_a)
    state_b = await short_term.get_state(user_id=user, thread_id=thread_b)
    assert state_a is not None and state_b is not None
    assert state_a["messages"][0]["content"] == "A message"
    assert state_b["messages"][0]["content"] == "B message"


@pytest.mark.asyncio
async def test_different_user_cannot_access_thread(
    short_term: ShortTermMemoryService,
) -> None:
    owner = new_user_id()
    attacker = new_user_id()
    thread = _track(short_term, new_thread_id())

    await short_term.send_message(
        user_id=owner, thread_id=thread, request_id="r1", content="Private"
    )

    with pytest.raises(UserIsolationError):
        await short_term.get_state(user_id=attacker, thread_id=thread)
    with pytest.raises(UserIsolationError):
        await short_term.send_message(
            user_id=attacker, thread_id=thread, request_id="r2", content="Intrusion"
        )


@pytest.mark.asyncio
async def test_deterministic_response(short_term: ShortTermMemoryService) -> None:
    user = new_user_id()
    thread = _track(short_term, new_thread_id())
    result = await short_term.send_message(
        user_id=user, thread_id=thread, request_id="r1", content="hello"
    )
    assert result["response_text"] == (
        'Received: "hello". This conversation has 1 user message(s).'
    )


@pytest.mark.asyncio
async def test_state_survives_restart(
    short_term: ShortTermMemoryService, redis_client: Redis
) -> None:
    user = new_user_id()
    thread = _track(short_term, new_thread_id())
    await short_term.send_message(
        user_id=user, thread_id=thread, request_id="r1", content="Persist me"
    )

    # Simulate a process restart: brand-new checkpointer, graph, and service.
    fresh_checkpointer = await build_checkpointer(redis_url=REDIS_URL, ttl_seconds=TTL_SECONDS)
    fresh_ownership = ThreadOwnershipRegistry(redis_client, ttl_seconds=TTL_SECONDS)
    fresh_service = ShortTermMemoryService(
        build_short_term_graph(fresh_checkpointer), fresh_ownership
    )

    state = await fresh_service.get_state(user_id=user, thread_id=thread)
    assert state is not None
    assert state["messages"][0]["content"] == "Persist me"
