"""
Deduplication for long-term memory (Instructions section 7.2, Phase 8).

Two independent checks, handled separately as the spec requires:

  * EXACT duplicate: identical normalized content (same content_hash). Cheap tag
    lookup. If found, the new write is redundant.

  * SEMANTIC duplicate: different words, same meaning. Found via vector KNN — if
    the nearest active memory's cosine similarity is at or above the dedup
    threshold, the new write is treated as a duplicate.

These functions only DETECT duplicates. The repository decides what to do
(ignore, supersede, create).
"""

from redis.asyncio import Redis

from memory.long_term.index import (
    VectorIndexConfig,
    find_by_content_hash,
    knn_search,
)


async def find_exact_duplicate(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    content_hash: str,
) -> str | None:
    """Return the memory_id of an active exact duplicate, or None."""
    keys = await find_by_content_hash(redis, config, user_id=user_id, content_hash=content_hash)
    if not keys:
        return None
    # The hash key is "<prefix><memory_id>"; strip the prefix.
    return keys[0].removeprefix(config.key_prefix)


async def find_semantic_duplicate(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    embedding: list[float],
    threshold: float,
) -> tuple[str, float] | None:
    """Return (memory_id, similarity) of the nearest active memory if its cosine
    similarity is >= threshold, else None.

    RediSearch returns cosine DISTANCE; similarity = 1 - distance for normalized
    vectors.
    """
    matches = await knn_search(
        redis,
        config,
        query_vector=embedding,
        user_id=user_id,
        k=1,
        return_fields=("memory_id",),
    )
    if not matches:
        return None
    nearest = matches[0]
    similarity = 1.0 - nearest.score
    if similarity >= threshold:
        return nearest.fields["memory_id"], similarity
    return None
