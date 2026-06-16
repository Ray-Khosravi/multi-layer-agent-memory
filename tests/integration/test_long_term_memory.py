"""
Integration tests for the long-term memory repository (Phase 8).

Requires a live Redis Stack. Each test builds a uniquely named index and drops
it on teardown.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from core.exceptions import UserIsolationError
from llm.embeddings import DeterministicEmbeddingProvider
from memory.long_term.index import VectorIndexConfig, drop_index, ensure_index
from memory.long_term.lifecycle import soft_delete
from memory.long_term.repository import (
    LongTermMemoryRepository,
    WriteAction,
)
from memory.long_term.schema import LongTermMemory, MemoryType

pytestmark = pytest.mark.integration

DIM = 64


@pytest_asyncio.fixture
async def repo(
    redis_bytes_client: Redis,
) -> AsyncIterator[LongTermMemoryRepository]:
    suffix = uuid.uuid4().hex[:8]
    config = VectorIndexConfig(
        index_name=f"ltm_{suffix}", key_prefix=f"ltm:{suffix}:", dimension=DIM
    )
    await ensure_index(redis_bytes_client, config)
    provider = DeterministicEmbeddingProvider(dimension=DIM)
    repository = LongTermMemoryRepository(
        redis_bytes_client, config, provider, dedup_threshold=0.90
    )
    yield repository
    await drop_index(redis_bytes_client, config.index_name, delete_documents=True)


def _mem(user_id: str, content: str, **kwargs) -> LongTermMemory:
    return LongTermMemory(
        user_id=user_id, content=content, memory_type=MemoryType.PREFERENCE, **kwargs
    )


@pytest.mark.asyncio
async def test_create_new_memory(repo: LongTermMemoryRepository) -> None:
    result = await repo.add(_mem("A", "User prefers aisle seats"))
    assert result.action == WriteAction.CREATED
    fetched = await repo.get(user_id="A", memory_id=result.memory_id)
    assert fetched is not None
    assert fetched.content == "User prefers aisle seats"


@pytest.mark.asyncio
async def test_exact_duplicate_ignored(repo: LongTermMemoryRepository) -> None:
    first = await repo.add(_mem("A", "User prefers aisle seats"))
    # Same content (different case/spacing) -> same content_hash -> ignored.
    second = await repo.add(_mem("A", "user prefers   AISLE seats"))
    assert second.action == WriteAction.IGNORED_EXACT_DUPLICATE
    assert second.memory_id == first.memory_id


@pytest.mark.asyncio
async def test_semantic_duplicate_ignored(repo: LongTermMemoryRepository) -> None:
    await repo.add(_mem("A", "User enjoys quiet hotels close to the metro station"))
    # Near-identical meaning, different exact words.
    result = await repo.add(_mem("A", "User enjoys quiet hotels close to the metro station nearby"))
    assert result.action == WriteAction.IGNORED_SEMANTIC_DUPLICATE


@pytest.mark.asyncio
async def test_contradiction_supersedes(repo: LongTermMemoryRepository) -> None:
    first = await repo.add(_mem("A", "User prefers aisle seats"))
    result = await repo.add(_mem("A", "User prefers window seats"))
    assert result.action == WriteAction.SUPERSEDED
    assert result.superseded_id == first.memory_id

    # The old memory is no longer retrievable; the new one is.
    active = await repo.retrieve(query="seat preference", user_id="A", k=10)
    contents = [m.content for m in active]
    assert "User prefers window seats" in contents
    assert "User prefers aisle seats" not in contents


@pytest.mark.asyncio
async def test_deleted_memory_not_retrieved(repo: LongTermMemoryRepository) -> None:
    created = await repo.add(_mem("A", "User likes early morning flights"))
    await soft_delete(repo._redis, repo._config, user_id="A", memory_id=created.memory_id)
    results = await repo.retrieve(query="morning flights", user_id="A", k=10)
    assert all(m.memory_id != created.memory_id for m in results)


@pytest.mark.asyncio
async def test_expired_memory_not_retrieved(repo: LongTermMemoryRepository) -> None:
    past = datetime.now(UTC) - timedelta(days=1)
    await repo.add(_mem("A", "Temporary constraint about budget", expires_at=past))
    results = await repo.retrieve(query="budget constraint", user_id="A", k=10)
    assert results == []


@pytest.mark.asyncio
async def test_retrieval_limited_to_active(repo: LongTermMemoryRepository) -> None:
    r1 = await repo.add(_mem("A", "User wants vegetarian meals"))
    await repo.add(_mem("A", "User wants a rental car at the airport"))
    await soft_delete(repo._redis, repo._config, user_id="A", memory_id=r1.memory_id)

    results = await repo.retrieve(query="meals and cars", user_id="A", k=10)
    ids = {m.memory_id for m in results}
    assert r1.memory_id not in ids


@pytest.mark.asyncio
async def test_user_isolation_on_retrieve(repo: LongTermMemoryRepository) -> None:
    await repo.add(_mem("A", "User prefers aisle seats"))
    await repo.add(_mem("B", "User prefers aisle seats"))
    results_b = await repo.retrieve(query="aisle seats", user_id="B", k=10)
    assert all(m.user_id == "B" for m in results_b)
    assert len(results_b) == 1


@pytest.mark.asyncio
async def test_get_other_users_memory_raises(repo: LongTermMemoryRepository) -> None:
    created = await repo.add(_mem("A", "Private preference"))
    with pytest.raises(UserIsolationError):
        await repo.get(user_id="B", memory_id=created.memory_id)


@pytest.mark.asyncio
async def test_access_count_increments_on_retrieve(
    repo: LongTermMemoryRepository,
) -> None:
    created = await repo.add(_mem("A", "User prefers a non-smoking room"))
    await repo.retrieve(query="non-smoking room", user_id="A", k=5)
    fetched = await repo.get(user_id="A", memory_id=created.memory_id)
    assert fetched is not None
    assert fetched.access_count >= 1
    assert fetched.last_accessed_at is not None
