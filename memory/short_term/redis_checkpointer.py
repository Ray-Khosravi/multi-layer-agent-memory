"""
RedisSaver checkpointer factory + thread ownership (Phase 6).

Two responsibilities:

  1. build_checkpointer(): construct an AsyncRedisSaver from settings and run
     its one-time index setup. This is the line that attaches durable short-term
     memory to LangGraph.

  2. ThreadOwnershipRegistry: LangGraph identifies a conversation only by
     thread_id and does NOT know which user owns it. We store ownership
     separately (thread_owner:{thread_id} -> user_id) so one user can never read
     or write another user's conversation thread.
"""

from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from redis.asyncio import Redis

from core.constants import THREAD_OWNER_KEY_TEMPLATE
from core.exceptions import NotFoundError, UserIsolationError
from memory.short_term.retention import build_checkpointer_ttl_config


async def build_checkpointer(
    *, redis_url: str, ttl_seconds: int, refresh_on_read: bool = True
) -> AsyncRedisSaver:
    """Create an AsyncRedisSaver and run its index setup.

    The returned saver is ready to pass to StateGraph.compile(checkpointer=...).
    """
    saver = AsyncRedisSaver(
        redis_url=redis_url,
        ttl=build_checkpointer_ttl_config(ttl_seconds=ttl_seconds, refresh_on_read=refresh_on_read),
    )
    # asetup() creates the RediSearch indices the saver relies on. Idempotent.
    await saver.asetup()
    return saver


class ThreadOwnershipRegistry:
    """Tracks which user owns which conversation thread."""

    def __init__(
        self,
        redis: Redis,
        *,
        ttl_seconds: int,
        key_template: str = THREAD_OWNER_KEY_TEMPLATE,
    ) -> None:
        self._redis = redis
        self._ttl_seconds = ttl_seconds
        self._key_template = key_template

    def _key(self, thread_id: str) -> str:
        return self._key_template.format(thread_id=thread_id)

    async def owner_of(self, thread_id: str) -> str | None:
        return await self._redis.get(self._key(thread_id))

    async def claim(self, *, user_id: str, thread_id: str) -> None:
        """Claim a thread for a user, or validate an existing claim.

        First use claims the thread. Subsequent uses must come from the same
        user, otherwise UserIsolationError is raised.
        """
        key = self._key(thread_id)
        # SET NX: only set if the thread has no owner yet.
        claimed = await self._redis.set(key, user_id, nx=True, ex=self._ttl_seconds)
        if claimed:
            return
        owner = await self._redis.get(key)
        if owner != user_id:
            raise UserIsolationError(
                "Thread is owned by a different user",
                details={"thread_id": thread_id},
            )
        # Same owner: refresh the TTL so an active thread does not expire.
        await self._redis.expire(key, self._ttl_seconds)

    async def validate(self, *, user_id: str, thread_id: str, must_exist: bool = False) -> None:
        """Validate access without claiming.

        Raises UserIsolationError if another user owns the thread, and
        NotFoundError if must_exist is True but the thread has no owner.
        """
        owner = await self.owner_of(thread_id)
        if owner is None:
            if must_exist:
                raise NotFoundError("Thread does not exist", details={"thread_id": thread_id})
            return
        if owner != user_id:
            raise UserIsolationError(
                "Thread is owned by a different user",
                details={"thread_id": thread_id},
            )

    async def release(self, thread_id: str) -> None:
        await self._redis.delete(self._key(thread_id))
