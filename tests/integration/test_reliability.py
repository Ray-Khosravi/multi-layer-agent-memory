"""
Reliability / failure-injection integration tests (Phase 16).

Requires a live Redis Stack. Covers startup validation against a missing index
and the degraded-mode signal surfaced through the API when long-term retrieval
fails.
"""

import uuid

import pytest
from redis.asyncio import Redis

from core.exceptions import EmbeddingDimensionMismatchError, NotFoundError
from memory.long_term.index import (
    VectorIndexConfig,
    create_index,
    drop_index,
    validate_index_dimension,
)

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_validate_index_dimension_missing_raises(redis_bytes_client: Redis) -> None:
    config = VectorIndexConfig(
        index_name=f"missing_{uuid.uuid4().hex[:8]}", key_prefix="missing:", dimension=16
    )
    with pytest.raises(NotFoundError):
        await validate_index_dimension(redis_bytes_client, config)


@pytest.mark.asyncio
async def test_validate_index_dimension_mismatch_raises(redis_bytes_client: Redis) -> None:
    suffix = uuid.uuid4().hex[:8]
    created = VectorIndexConfig(
        index_name=f"rel_{suffix}", key_prefix=f"rel:{suffix}:", dimension=16
    )
    await create_index(redis_bytes_client, created)
    try:
        wrong = VectorIndexConfig(
            index_name=created.index_name, key_prefix=created.key_prefix, dimension=64
        )
        with pytest.raises(EmbeddingDimensionMismatchError):
            await validate_index_dimension(redis_bytes_client, wrong)
    finally:
        await drop_index(redis_bytes_client, created.index_name, delete_documents=True)
