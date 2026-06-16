"""
Shared pytest fixtures.

Lightweight fixtures live here. Redis fixtures are shared at the root so both
integration and end-to-end tests can use them; they skip (not fail) when Redis
is unavailable, so the unit suite still runs without Docker.
"""

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from redis.asyncio import Redis
from redis.exceptions import RedisError

from core.clock import FixedClock

REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379")


@pytest.fixture
def fixed_clock() -> FixedClock:
    """A clock frozen at a known instant for deterministic timestamp tests."""
    return FixedClock(datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC))


@pytest_asyncio.fixture
async def redis_client() -> AsyncIterator[Redis]:
    """A decoded async Redis client, skipped if the server is unavailable."""
    client: Redis = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        await client.ping()
    except (OSError, RedisError):
        await client.aclose()
        pytest.skip("Redis is not available; run `docker compose up -d`")
    yield client
    await client.aclose()


@pytest_asyncio.fixture
async def redis_bytes_client() -> AsyncIterator[Redis]:
    """A bytes-mode async Redis client for raw float32 vector operations."""
    client: Redis = Redis.from_url(REDIS_URL, decode_responses=False)
    try:
        await client.ping()
    except (OSError, RedisError):
        await client.aclose()
        pytest.skip("Redis is not available; run `docker compose up -d`")
    yield client
    await client.aclose()


@pytest_asyncio.fixture
async def conversation_service(redis_client: Redis, redis_bytes_client: Redis):
    """Wire the full Phase 10 stack (all memory layers + fake LLM) into one
    ConversationService. Uses uniquely namespaced keys and cleans them up.
    """
    import uuid

    from agent.graph.builder import build_conversation_graph
    from agent.graph.nodes import WorkflowNodes
    from agent.services.context_assembler import ContextAssembler
    from agent.services.conversation_service import ConversationService
    from agent.services.summarization_service import SummarizationService
    from llm.embeddings import DeterministicEmbeddingProvider
    from llm.fake import FakeChatModel
    from memory.long_term.index import (
        VectorIndexConfig,
        drop_index,
        ensure_index,
    )
    from memory.long_term.repository import LongTermMemoryRepository
    from memory.policy.confirmation import ConfirmationService
    from memory.policy.decision_engine import DecisionEngine
    from memory.short_term.redis_checkpointer import (
        ThreadOwnershipRegistry,
        build_checkpointer,
    )
    from memory.structured.repository import StructuredProfileRepository

    dim = 64
    suffix = uuid.uuid4().hex[:8]
    config = VectorIndexConfig(index_name=f"wf_{suffix}", key_prefix=f"wf:{suffix}:", dimension=dim)
    await ensure_index(redis_bytes_client, config)

    provider = DeterministicEmbeddingProvider(dimension=dim)
    profile_repo = StructuredProfileRepository(
        redis_client, key_template=f"wfprofile:{suffix}:{{user_id}}"
    )
    memory_repo = LongTermMemoryRepository(
        redis_bytes_client, config, provider, dedup_threshold=0.95
    )
    nodes = WorkflowNodes(
        profile_repo=profile_repo,
        memory_repo=memory_repo,
        assembler=ContextAssembler(max_tokens=1500, max_memories=10),
        policy=DecisionEngine(),
        llm=FakeChatModel(),
        summarizer=SummarizationService(),
        confirmation=ConfirmationService(),
        max_retrieved=10,
    )
    checkpointer = await build_checkpointer(redis_url=REDIS_URL, ttl_seconds=3600)
    ownership = ThreadOwnershipRegistry(
        redis_client, ttl_seconds=3600, key_template=f"wfowner:{suffix}:{{thread_id}}"
    )
    service = ConversationService(build_conversation_graph(nodes, checkpointer), ownership)
    service._threads = []  # type: ignore[attr-defined]

    yield service

    for thread_id in service._threads:  # type: ignore[attr-defined]
        try:
            await checkpointer.adelete_thread(thread_id)
        except Exception:
            pass
        await ownership.release(thread_id)
    async for key in redis_client.scan_iter(match=f"wfprofile:{suffix}:*"):
        await redis_client.delete(key)
    await drop_index(redis_bytes_client, config.index_name, delete_documents=True)


@pytest_asyncio.fixture
async def app_context():
    """A fully wired AppContext (namespaced) for end-to-end tests that assert on
    the repositories directly."""
    import uuid

    from sqlalchemy.exc import SQLAlchemyError

    from apps.api.context import build_app_context
    from core.config import get_settings

    namespace = f"e2e:{uuid.uuid4().hex[:8]}:"
    try:
        context = await build_app_context(get_settings(), namespace=namespace)
    except (OSError, RedisError, SQLAlchemyError):
        pytest.skip("Redis/PostgreSQL not available; run `docker compose up -d`")

    context._namespace = namespace  # type: ignore[attr-defined]
    yield context

    async for key in context.redis_client.scan_iter(match=f"{namespace}*"):
        await context.redis_client.delete(key)
    await context.aclose(drop_data=True)


@pytest_asyncio.fixture
async def api_client():
    """A live FastAPI test client backed by Redis + PostgreSQL, namespaced."""
    import uuid

    import httpx
    from sqlalchemy.exc import SQLAlchemyError

    from apps.api.context import build_app_context
    from apps.api.main import create_app
    from core.config import get_settings

    namespace = f"apitest:{uuid.uuid4().hex[:8]}:"
    settings = get_settings()
    try:
        context = await build_app_context(settings, namespace=namespace)
    except (OSError, RedisError, SQLAlchemyError):
        pytest.skip("Redis/PostgreSQL not available; run `docker compose up -d`")

    app = create_app(context=context)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    async for key in context.redis_client.scan_iter(match=f"{namespace}*"):
        await context.redis_client.delete(key)
    await context.aclose(drop_data=True)
