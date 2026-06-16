"""
Integration tests for the vector index (Phase 7).

Requires a live Redis Stack. Each test builds a uniquely named index and drops
it (with its documents) on teardown.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from core.exceptions import EmbeddingDimensionMismatchError
from llm.embeddings import DeterministicEmbeddingProvider
from memory.long_term.index import (
    VectorIndexConfig,
    create_index,
    drop_index,
    ensure_index,
    knn_search,
    upsert_memory_hash,
    validate_index_dimension,
)

pytestmark = pytest.mark.integration

DIM = 32


@pytest_asyncio.fixture
async def vector_env(
    redis_bytes_client: Redis,
) -> AsyncIterator[tuple[Redis, VectorIndexConfig, DeterministicEmbeddingProvider]]:
    suffix = uuid.uuid4().hex[:8]
    config = VectorIndexConfig(
        index_name=f"test_mem_{suffix}",
        key_prefix=f"testmem:{suffix}:",
        dimension=DIM,
    )
    provider = DeterministicEmbeddingProvider(dimension=DIM)
    await ensure_index(redis_bytes_client, config)
    yield redis_bytes_client, config, provider
    await drop_index(redis_bytes_client, config.index_name, delete_documents=True)


async def _add(
    redis: Redis,
    config: VectorIndexConfig,
    provider: DeterministicEmbeddingProvider,
    *,
    memory_id: str,
    user_id: str,
    content: str,
    memory_type: str = "preference",
    status: str = "active",
) -> None:
    embedding = await provider.embed(content)
    await upsert_memory_hash(
        redis,
        config,
        memory_id=memory_id,
        user_id=user_id,
        content=content,
        memory_type=memory_type,
        status=status,
        embedding=embedding,
    )


@pytest.mark.asyncio
async def test_relevant_result_appears(vector_env) -> None:
    redis, config, provider = vector_env
    await _add(
        redis,
        config,
        provider,
        memory_id="m1",
        user_id="A",
        content="User prefers aisle seats on long flights",
    )
    await _add(
        redis,
        config,
        provider,
        memory_id="m2",
        user_id="A",
        content="User is vegetarian and wants meal options",
    )

    query_vec = await provider.embed("aisle seat preference")
    results = await knn_search(redis, config, query_vector=query_vec, user_id="A", k=5)

    assert len(results) >= 1
    # The aisle memory must rank first (smallest cosine distance).
    assert results[0].fields["memory_id"] == "m1"


@pytest.mark.asyncio
async def test_other_users_memory_never_appears(vector_env) -> None:
    redis, config, provider = vector_env
    await _add(
        redis, config, provider, memory_id="a1", user_id="A", content="aisle seats preferred"
    )
    await _add(
        redis, config, provider, memory_id="b1", user_id="B", content="aisle seats preferred"
    )

    query_vec = await provider.embed("aisle seats")
    results = await knn_search(redis, config, query_vector=query_vec, user_id="A", k=10)

    returned_ids = {r.fields["memory_id"] for r in results}
    assert "a1" in returned_ids
    assert "b1" not in returned_ids  # user B's memory must be invisible to A


@pytest.mark.asyncio
async def test_deleted_memory_does_not_appear(vector_env) -> None:
    redis, config, provider = vector_env
    await _add(
        redis,
        config,
        provider,
        memory_id="active1",
        user_id="A",
        content="quiet hotels near transit",
        status="active",
    )
    await _add(
        redis,
        config,
        provider,
        memory_id="deleted1",
        user_id="A",
        content="quiet hotels near transit",
        status="deleted",
    )

    query_vec = await provider.embed("quiet hotel near transit")
    results = await knn_search(redis, config, query_vector=query_vec, user_id="A", k=10)

    returned_ids = {r.fields["memory_id"] for r in results}
    assert "active1" in returned_ids
    assert "deleted1" not in returned_ids


@pytest.mark.asyncio
async def test_wrong_memory_type_does_not_appear(vector_env) -> None:
    redis, config, provider = vector_env
    await _add(
        redis,
        config,
        provider,
        memory_id="pref1",
        user_id="A",
        content="window seats please",
        memory_type="preference",
    )
    await _add(
        redis,
        config,
        provider,
        memory_id="fb1",
        user_id="A",
        content="window seats please",
        memory_type="feedback",
    )

    query_vec = await provider.embed("window seats")
    results = await knn_search(
        redis,
        config,
        query_vector=query_vec,
        user_id="A",
        k=10,
        memory_types=["preference"],
    )

    returned_ids = {r.fields["memory_id"] for r in results}
    assert "pref1" in returned_ids
    assert "fb1" not in returned_ids


@pytest.mark.asyncio
async def test_dimension_mismatch_fails_clearly(
    redis_bytes_client: Redis,
) -> None:
    suffix = uuid.uuid4().hex[:8]
    created = VectorIndexConfig(
        index_name=f"test_dim_{suffix}", key_prefix=f"testdim:{suffix}:", dimension=16
    )
    await create_index(redis_bytes_client, created)
    try:
        # Same index name, but the caller now claims a different dimension.
        wrong = VectorIndexConfig(
            index_name=created.index_name, key_prefix=created.key_prefix, dimension=32
        )
        with pytest.raises(EmbeddingDimensionMismatchError):
            await validate_index_dimension(redis_bytes_client, wrong)
        # ensure_index must also refuse to proceed on mismatch.
        with pytest.raises(EmbeddingDimensionMismatchError):
            await ensure_index(redis_bytes_client, wrong)
    finally:
        await drop_index(redis_bytes_client, created.index_name, delete_documents=True)
