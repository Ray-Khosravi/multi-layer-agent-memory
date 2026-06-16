"""
Redis fixed-window rate limiter (Instructions section 21, Phase 17).

A counter per key per window: the first request in a window sets the TTL, and
requests beyond the limit are rejected. Simple and good enough for protecting
endpoints; a sliding-window or token-bucket variant can replace it later without
changing callers.
"""

from redis.asyncio import Redis


class RedisRateLimiter:
    def __init__(
        self,
        redis: Redis,
        *,
        limit: int,
        window_seconds: int,
        prefix: str = "ratelimit:",
    ) -> None:
        self._redis = redis
        self._limit = limit
        self._window = window_seconds
        self._prefix = prefix

    async def check(self, key: str) -> bool:
        """Increment the counter for `key`; return True if within the limit."""
        full_key = f"{self._prefix}{key}"
        count = await self._redis.incr(full_key)
        if count == 1:
            await self._redis.expire(full_key, self._window)
        return count <= self._limit
