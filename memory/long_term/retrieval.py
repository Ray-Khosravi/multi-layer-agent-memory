"""
Basic long-term retrieval (Phase 8).

Returns full LongTermMemory objects for a user's query, filtered to active,
non-expired memories above a similarity threshold. Hybrid reranking (recency and
importance weighting) and context assembly are added in Phase 9; this is the
foundation those build on.
"""

from redis.asyncio import Redis

from core.clock import SYSTEM_CLOCK, Clock
from memory.long_term.index import VectorIndexConfig, knn_search
from memory.long_term.lifecycle import touch_access
from memory.long_term.schema import LongTermMemory
from memory.long_term.serialization import memory_from_hash


async def retrieve_with_scores(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    embedding: list[float],
    user_id: str,
    k: int = 10,
    memory_types: list[str] | None = None,
    similarity_threshold: float = 0.0,
    touch: bool = True,
    clock: Clock = SYSTEM_CLOCK,
) -> list[tuple[LongTermMemory, float]]:
    """Like retrieve(), but returns each memory paired with its cosine similarity.

    Used by hybrid reranking, which needs the raw similarity to combine with
    recency and importance.
    """
    now_epoch = clock.now().timestamp()
    matches = await knn_search(
        redis,
        config,
        query_vector=embedding,
        user_id=user_id,
        k=k,
        memory_types=memory_types,
        statuses=("active",),
        min_expires_at=now_epoch,
        return_fields=("memory_id",),
    )

    results: list[tuple[LongTermMemory, float]] = []
    for match in matches:
        similarity = 1.0 - match.score
        if similarity < similarity_threshold:
            continue
        raw = await redis.hgetall(match.memory_key)
        if not raw:
            continue
        memory = memory_from_hash(raw)
        # Defense in depth: never return another user's memory.
        if memory.user_id != user_id:
            continue
        results.append((memory, similarity))
        if touch:
            await touch_access(redis, config, memory_id=memory.memory_id, clock=clock)
    return results


async def retrieve(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    embedding: list[float],
    user_id: str,
    k: int = 10,
    memory_types: list[str] | None = None,
    similarity_threshold: float = 0.0,
    touch: bool = True,
    clock: Clock = SYSTEM_CLOCK,
) -> list[LongTermMemory]:
    """Retrieve active, non-expired memories for a user, ranked by similarity."""
    scored = await retrieve_with_scores(
        redis,
        config,
        embedding=embedding,
        user_id=user_id,
        k=k,
        memory_types=memory_types,
        similarity_threshold=similarity_threshold,
        touch=touch,
        clock=clock,
    )
    return [memory for memory, _similarity in scored]
