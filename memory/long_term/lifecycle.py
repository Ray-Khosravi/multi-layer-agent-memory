"""
Long-term memory lifecycle operations (Instructions section 7.2, Phase 8).

State transitions are just hash-field updates: because `status` is indexed, an
HSET that changes it re-indexes the document, so retrieval immediately stops
returning a superseded/deleted/expired memory. We never physically delete a
record here (soft delete), preserving history for audit.
"""

from redis.asyncio import Redis

from core.clock import SYSTEM_CLOCK, Clock
from core.exceptions import NotFoundError, UserIsolationError
from memory.long_term.index import VectorIndexConfig, _decode, _escape_tag
from memory.long_term.schema import MemoryStatus


def _key(config: VectorIndexConfig, memory_id: str) -> str:
    return f"{config.key_prefix}{memory_id}"


async def _assert_owned(
    redis: Redis, config: VectorIndexConfig, *, user_id: str, memory_id: str
) -> None:
    """Verify the memory exists and belongs to user_id before mutating it."""
    stored = await redis.hget(_key(config, memory_id), "user_id")
    if stored is None:
        raise NotFoundError("Memory not found", details={"memory_id": memory_id})
    if _decode(stored) != user_id:
        raise UserIsolationError(
            "Memory belongs to a different user", details={"memory_id": memory_id}
        )


async def set_status(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    memory_id: str,
    status: MemoryStatus,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    await _assert_owned(redis, config, user_id=user_id, memory_id=memory_id)
    await redis.hset(
        _key(config, memory_id),
        mapping={"status": status.value, "updated_at": clock.now().timestamp()},
    )


async def supersede(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    memory_id: str,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    await set_status(
        redis,
        config,
        user_id=user_id,
        memory_id=memory_id,
        status=MemoryStatus.SUPERSEDED,
        clock=clock,
    )


async def soft_delete(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    memory_id: str,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    await set_status(
        redis,
        config,
        user_id=user_id,
        memory_id=memory_id,
        status=MemoryStatus.DELETED,
        clock=clock,
    )


async def touch_access(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    memory_id: str,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    """Record that a memory was retrieved: bump access_count and last_accessed."""
    key = _key(config, memory_id)
    await redis.hincrby(key, "access_count", 1)
    await redis.hset(key, "last_accessed_at", clock.now().timestamp())


async def prune_expired(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    clock: Clock = SYSTEM_CLOCK,
) -> int:
    """Mark a user's past-expiry active memories as expired. Returns the count."""
    now = clock.now().timestamp()
    query = (
        "(@user_id:{" + _escape_tag(user_id) + f"}} @status:{{active}} @expires_at:[-inf {now}])"
    )
    raw = await redis.execute_command(
        "FT.SEARCH", config.index_name, query, "NOCONTENT", "LIMIT", "0", "1000", "DIALECT", "2"
    )
    keys = [_decode(key) for key in raw[1:]]
    for key in keys:
        await redis.hset(key, mapping={"status": MemoryStatus.EXPIRED.value, "updated_at": now})
    return len(keys)
