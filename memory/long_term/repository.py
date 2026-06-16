"""
Long-term memory repository (Instructions section 7.2, Phase 8).

The write pipeline (add) enforces the spec's memory hygiene at storage time:

    embed -> exact-duplicate check -> semantic-duplicate check ->
    contradiction check (supersede) -> create

Reads go through retrieval.retrieve (active, non-expired, user-scoped). The
repository holds the embedding provider so callers pass plain text/memories and
never deal with vectors directly.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis

from core.clock import SYSTEM_CLOCK, Clock
from core.exceptions import UserIsolationError
from llm.protocols import EmbeddingProvider
from memory.long_term.deduplication import (
    find_exact_duplicate,
    find_semantic_duplicate,
)
from memory.long_term.index import (
    VectorIndexConfig,
    knn_search,
    list_user_memory_keys,
)
from memory.long_term.lifecycle import supersede
from memory.long_term.reranking import RerankWeights, ScoredMemory, rerank
from memory.long_term.retrieval import retrieve, retrieve_with_scores
from memory.long_term.schema import LongTermMemory
from memory.long_term.serialization import memory_from_hash, memory_to_mapping
from memory.policy.contradiction import detect_contradiction


class WriteAction(StrEnum):
    CREATED = "created"
    IGNORED_EXACT_DUPLICATE = "ignored_exact_duplicate"
    IGNORED_SEMANTIC_DUPLICATE = "ignored_semantic_duplicate"
    SUPERSEDED = "superseded"


class WriteResult(BaseModel):
    """Outcome of an add() call."""

    model_config = ConfigDict(validate_assignment=True)

    action: WriteAction
    memory_id: str | None = None
    superseded_id: str | None = None
    reason: str = Field(default="")


class LongTermMemoryRepository:
    """Vector-backed repository for a user's long-term memories."""

    def __init__(
        self,
        redis: Redis,
        config: VectorIndexConfig,
        embedding_provider: EmbeddingProvider,
        *,
        dedup_threshold: float = 0.92,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._redis = redis
        self._config = config
        self._embeddings = embedding_provider
        self._dedup_threshold = dedup_threshold
        self._clock = clock

    def _key(self, memory_id: str) -> str:
        return f"{self._config.key_prefix}{memory_id}"

    async def add(self, memory: LongTermMemory) -> WriteResult:
        """Run the write pipeline for one memory."""
        embedding = await self._embeddings.embed(memory.content)

        # 1. Exact duplicate — identical normalized content already stored.
        exact = await find_exact_duplicate(
            self._redis,
            self._config,
            user_id=memory.user_id,
            content_hash=memory.content_hash,
        )
        if exact is not None:
            return WriteResult(
                action=WriteAction.IGNORED_EXACT_DUPLICATE,
                memory_id=exact,
                reason="An identical active memory already exists.",
            )

        # 2. Contradiction — same dimension, different value -> supersede old.
        similar = await self._similar_active(memory.user_id, embedding, k=5)
        contradicted = detect_contradiction(memory.content, similar)
        if contradicted is not None:
            await supersede(
                self._redis,
                self._config,
                user_id=memory.user_id,
                memory_id=contradicted.memory_id,
                clock=self._clock,
            )
            await self._write(memory, embedding)
            return WriteResult(
                action=WriteAction.SUPERSEDED,
                memory_id=memory.memory_id,
                superseded_id=contradicted.memory_id,
                reason="New memory contradicts and supersedes a previous one.",
            )

        # 3. Semantic duplicate — near-identical meaning, no contradiction.
        semantic = await find_semantic_duplicate(
            self._redis,
            self._config,
            user_id=memory.user_id,
            embedding=embedding,
            threshold=self._dedup_threshold,
        )
        if semantic is not None:
            existing_id, _similarity = semantic
            return WriteResult(
                action=WriteAction.IGNORED_SEMANTIC_DUPLICATE,
                memory_id=existing_id,
                reason="A semantically equivalent active memory already exists.",
            )

        # 4. Otherwise, create.
        await self._write(memory, embedding)
        return WriteResult(
            action=WriteAction.CREATED,
            memory_id=memory.memory_id,
            reason="New memory stored.",
        )

    async def get(self, *, user_id: str, memory_id: str) -> LongTermMemory | None:
        """Fetch one memory, enforcing user ownership."""
        raw = await self._redis.hgetall(self._key(memory_id))
        if not raw:
            return None
        memory = memory_from_hash(raw)
        if memory.user_id != user_id:
            raise UserIsolationError(
                "Memory belongs to a different user", details={"memory_id": memory_id}
            )
        return memory

    async def list_for_user(self, user_id: str, *, limit: int = 50) -> list[LongTermMemory]:
        """List a user's active memories exactly as stored (for inspection)."""
        keys = await list_user_memory_keys(
            self._redis, self._config, user_id=user_id, limit=limit
        )
        memories: list[LongTermMemory] = []
        for key in keys:
            raw = await self._redis.hgetall(key)
            if raw:
                memories.append(memory_from_hash(raw))
        return memories

    async def delete_all_for_user(self, user_id: str) -> int:
        """Delete every memory (any status) for a user. Returns the count removed.

        Used by the demo reset endpoint to start from a clean slate. Passing no
        status filter means superseded/expired memories are cleared too.
        """
        keys = await list_user_memory_keys(
            self._redis, self._config, user_id=user_id, statuses=(), limit=1000
        )
        if keys:
            await self._redis.delete(*keys)
        return len(keys)

    async def retrieve(
        self,
        *,
        query: str,
        user_id: str,
        k: int = 10,
        memory_types: list[str] | None = None,
        similarity_threshold: float = 0.0,
    ) -> list[LongTermMemory]:
        """Retrieve active memories relevant to a free-text query."""
        embedding = await self._embeddings.embed(query)
        return await retrieve(
            self._redis,
            self._config,
            embedding=embedding,
            user_id=user_id,
            k=k,
            memory_types=memory_types,
            similarity_threshold=similarity_threshold,
            clock=self._clock,
        )

    async def retrieve_ranked(
        self,
        *,
        query: str,
        user_id: str,
        k: int = 10,
        memory_types: list[str] | None = None,
        similarity_threshold: float = 0.0,
        weights: RerankWeights | None = None,
    ) -> list[ScoredMemory]:
        """Retrieve and hybrid-rerank memories (similarity + recency + importance)."""
        embedding = await self._embeddings.embed(query)
        scored = await retrieve_with_scores(
            self._redis,
            self._config,
            embedding=embedding,
            user_id=user_id,
            k=k,
            memory_types=memory_types,
            similarity_threshold=similarity_threshold,
            clock=self._clock,
        )
        return rerank(scored, weights=weights, now=self._clock.now())

    async def _similar_active(
        self, user_id: str, embedding: list[float], *, k: int
    ) -> list[LongTermMemory]:
        matches = await knn_search(
            self._redis,
            self._config,
            query_vector=embedding,
            user_id=user_id,
            k=k,
            statuses=("active",),
            return_fields=("memory_id",),
        )
        memories: list[LongTermMemory] = []
        for match in matches:
            raw = await self._redis.hgetall(match.memory_key)
            if raw:
                memories.append(memory_from_hash(raw))
        return memories

    async def _write(self, memory: LongTermMemory, embedding: list[float]) -> None:
        mapping = memory_to_mapping(memory, embedding, dimension=self._config.dimension)
        await self._redis.hset(self._key(memory.memory_id), mapping=mapping)
