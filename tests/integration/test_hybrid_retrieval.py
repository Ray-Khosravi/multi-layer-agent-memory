"""
Integration tests for hybrid retrieval (Phase 9).

Requires a live Redis Stack. Verifies reranked retrieval surfaces relevant
memories first and excludes irrelevant ones below the similarity threshold.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from llm.embeddings import DeterministicEmbeddingProvider
from memory.long_term.index import VectorIndexConfig, drop_index, ensure_index
from memory.long_term.repository import LongTermMemoryRepository
from memory.long_term.schema import LongTermMemory, MemoryType

pytestmark = pytest.mark.integration

DIM = 64


@pytest_asyncio.fixture
async def repo(redis_bytes_client: Redis) -> AsyncIterator[LongTermMemoryRepository]:
    suffix = uuid.uuid4().hex[:8]
    config = VectorIndexConfig(
        index_name=f"hyb_{suffix}", key_prefix=f"hyb:{suffix}:", dimension=DIM
    )
    await ensure_index(redis_bytes_client, config)
    provider = DeterministicEmbeddingProvider(dimension=DIM)
    yield LongTermMemoryRepository(redis_bytes_client, config, provider, dedup_threshold=0.95)
    await drop_index(redis_bytes_client, config.index_name, delete_documents=True)


def _mem(content: str) -> LongTermMemory:
    return LongTermMemory(user_id="A", content=content, memory_type=MemoryType.PREFERENCE)


@pytest.mark.asyncio
async def test_relevant_preference_ranked_higher(repo: LongTermMemoryRepository) -> None:
    await repo.add(_mem("User prefers aisle seats on long flights"))
    await repo.add(_mem("User is vegetarian and wants meal options"))
    await repo.add(_mem("User enjoys hiking on weekends"))

    ranked = await repo.retrieve_ranked(query="aisle seat preference", user_id="A", k=10)
    assert ranked
    assert "aisle" in ranked[0].memory.content


@pytest.mark.asyncio
async def test_irrelevant_history_excluded_by_threshold(
    repo: LongTermMemoryRepository,
) -> None:
    await repo.add(_mem("User prefers aisle seats"))
    await repo.add(_mem("Unrelated note about gardening tools and soil"))

    ranked = await repo.retrieve_ranked(
        query="aisle seat preference", user_id="A", k=10, similarity_threshold=0.5
    )
    contents = [r.memory.content for r in ranked]
    assert any("aisle" in c for c in contents)
    assert all("gardening" not in c for c in contents)


@pytest.mark.asyncio
async def test_ranked_results_carry_scores(repo: LongTermMemoryRepository) -> None:
    await repo.add(_mem("User prefers quiet non-smoking hotels near transit"))
    ranked = await repo.retrieve_ranked(query="quiet hotel near transit", user_id="A", k=5)
    assert ranked
    assert 0.0 <= ranked[0].similarity <= 1.0
    assert ranked[0].score > 0.0
