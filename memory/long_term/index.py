"""
Redis vector index management and filtered KNN search (Phase 7).

This module owns the RediSearch vector index for long-term memory: creating it,
validating that its dimension matches the configured embedding dimension, and
running hybrid (filter + KNN) queries.

SECURITY: the query filter is built ONLY here, from trusted arguments. Every
search REQUIRES a user_id and always includes `@user_id:{...}`, so a query can
never return another user's memory. The LLM never supplies any part of this
filter (Instructions section 21).

Uses redis-py RediSearch commands directly (verified against Redis Stack) rather
than a higher-level wrapper, so the exact filter sent to Redis is explicit and
auditable. The client passed in must be in bytes mode (decode_responses=False)
because vectors are raw float32 bytes.
"""

import re
import struct
from dataclasses import dataclass

from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import ResponseError

from core.exceptions import EmbeddingDimensionMismatchError, NotFoundError

# RediSearch TAG values must escape these characters to be matched literally.
_TAG_ESCAPE_RE = re.compile(r"([,.<>{}\[\]\"':;!@#$%^&*()\-+=~/ \\])")


def _escape_tag(value: str) -> str:
    return _TAG_ESCAPE_RE.sub(r"\\\1", value)


def _decode(value: object) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


@dataclass(frozen=True)
class VectorIndexConfig:
    """Everything needed to address one vector index."""

    index_name: str
    key_prefix: str
    dimension: int
    distance_metric: str = "COSINE"


class VectorMatch(BaseModel):
    """One hit from a KNN search."""

    memory_key: str
    score: float
    fields: dict[str, str]


def encode_vector(vector: list[float], dimension: int) -> bytes:
    """Pack a float list into the float32 byte string RediSearch expects."""
    if len(vector) != dimension:
        raise EmbeddingDimensionMismatchError(
            "Vector length does not match index dimension",
            details={"vector_len": len(vector), "expected": dimension},
        )
    return struct.pack(f"{dimension}f", *vector)


# --- Index lifecycle -------------------------------------------------------
async def create_index(redis: Redis, config: VectorIndexConfig) -> None:
    """Create the vector index. No-op if it already exists.

    FLAT (exact) search is used rather than HNSW so results are deterministic —
    important for reproducible tests and evaluation.
    """
    try:
        await redis.execute_command(
            "FT.CREATE",
            config.index_name,
            "ON",
            "HASH",
            "PREFIX",
            "1",
            config.key_prefix,
            "SCHEMA",
            "memory_id",
            "TAG",
            "user_id",
            "TAG",
            "memory_type",
            "TAG",
            "status",
            "TAG",
            "task_type",
            "TAG",
            "content_hash",
            "TAG",
            "content",
            "TEXT",
            "importance",
            "NUMERIC",
            "SORTABLE",
            "confidence",
            "NUMERIC",
            "SORTABLE",
            "created_at",
            "NUMERIC",
            "SORTABLE",
            "expires_at",
            "NUMERIC",
            "SORTABLE",
            "embedding",
            "VECTOR",
            "FLAT",
            "6",
            "TYPE",
            "FLOAT32",
            "DIM",
            str(config.dimension),
            "DISTANCE_METRIC",
            config.distance_metric,
        )
    except ResponseError as exc:
        if "Index already exists" in str(exc):
            return
        raise


async def get_index_dimension(redis: Redis, index_name: str) -> int | None:
    """Return the vector dimension recorded in the index, or None if missing."""
    try:
        raw = await redis.execute_command("FT.INFO", index_name)
    except ResponseError as exc:
        if "Unknown index" in str(exc) or "no such index" in str(exc).lower():
            return None
        raise
    flat = _flatten(raw)
    for i, item in enumerate(flat[:-1]):
        if item.lower() == "dim":
            return int(flat[i + 1])
    return None


def _flatten(obj: object) -> list[str]:
    out: list[str] = []
    if isinstance(obj, list | tuple):
        for item in obj:
            out.extend(_flatten(item))
    else:
        out.append(_decode(obj))
    return out


async def index_exists(redis: Redis, index_name: str) -> bool:
    return await get_index_dimension(redis, index_name) is not None


async def ensure_index(redis: Redis, config: VectorIndexConfig) -> None:
    """Create the index if absent; fail loudly if it exists with a wrong dim.

    This is the startup guard the spec requires: index and embedding dimensions
    must agree or the application refuses to proceed.
    """
    existing = await get_index_dimension(redis, config.index_name)
    if existing is None:
        await create_index(redis, config)
        return
    if existing != config.dimension:
        raise EmbeddingDimensionMismatchError(
            "Existing index dimension does not match configured embedding dimension",
            details={"index_dim": existing, "configured_dim": config.dimension},
        )


async def validate_index_dimension(redis: Redis, config: VectorIndexConfig) -> None:
    """Raise if the index is missing or its dimension differs from config."""
    existing = await get_index_dimension(redis, config.index_name)
    if existing is None:
        raise NotFoundError(
            "Vector index does not exist", details={"index_name": config.index_name}
        )
    if existing != config.dimension:
        raise EmbeddingDimensionMismatchError(
            "Index dimension does not match configured embedding dimension",
            details={"index_dim": existing, "configured_dim": config.dimension},
        )


async def drop_index(redis: Redis, index_name: str, *, delete_documents: bool = False) -> None:
    """Drop the index. With delete_documents, also removes the hashes."""
    args = ["FT.DROPINDEX", index_name]
    if delete_documents:
        args.append("DD")
    try:
        await redis.execute_command(*args)
    except ResponseError as exc:
        if "Unknown index" in str(exc) or "no such index" in str(exc).lower():
            return
        raise


# --- Document write --------------------------------------------------------
async def upsert_memory_hash(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    memory_id: str,
    user_id: str,
    content: str,
    memory_type: str,
    status: str,
    embedding: list[float],
    task_type: str = "general",
    importance: float = 0.5,
    confidence: float = 0.5,
    created_at: int = 0,
) -> str:
    """Write a memory as a Redis hash the index will pick up. Returns the key.

    This is the low-level write used by tests; Phase 8's repository wraps it with
    deduplication, lifecycle, and audit logic.
    """
    key = f"{config.key_prefix}{memory_id}"
    await redis.hset(
        key,
        mapping={
            "memory_id": memory_id,
            "user_id": user_id,
            "content": content,
            "memory_type": memory_type,
            "status": status,
            "task_type": task_type,
            "importance": importance,
            "confidence": confidence,
            "created_at": created_at,
            "embedding": encode_vector(embedding, config.dimension),
        },
    )
    return key


# --- Filtered KNN search ---------------------------------------------------
def build_filter(
    *,
    user_id: str,
    memory_types: list[str] | None = None,
    statuses: tuple[str, ...] = ("active",),
    min_expires_at: float | None = None,
) -> str:
    """Construct the RediSearch pre-filter. ALWAYS scopes to one user.

    `min_expires_at` adds a numeric guard so memories whose expiry is in the past
    are excluded (no-expiry memories use a far-future sentinel, so they pass).
    """
    parts = ["@user_id:{" + _escape_tag(user_id) + "}"]
    if statuses:
        parts.append("@status:{" + "|".join(_escape_tag(s) for s in statuses) + "}")
    if memory_types:
        parts.append("@memory_type:{" + "|".join(_escape_tag(t) for t in memory_types) + "}")
    if min_expires_at is not None:
        parts.append(f"@expires_at:[{min_expires_at} inf]")
    return "(" + " ".join(parts) + ")"


async def knn_search(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    query_vector: list[float],
    user_id: str,
    k: int = 10,
    memory_types: list[str] | None = None,
    statuses: tuple[str, ...] = ("active",),
    min_expires_at: float | None = None,
    return_fields: tuple[str, ...] = ("memory_id", "content"),
) -> list[VectorMatch]:
    """Run a hybrid filter + KNN query, returning matches sorted by similarity."""
    filter_expr = build_filter(
        user_id=user_id,
        memory_types=memory_types,
        statuses=statuses,
        min_expires_at=min_expires_at,
    )
    query = f"{filter_expr}=>[KNN {k} @embedding $vec AS score]"
    returns = ("score", *return_fields)
    raw = await redis.execute_command(
        "FT.SEARCH",
        config.index_name,
        query,
        "PARAMS",
        "2",
        "vec",
        encode_vector(query_vector, config.dimension),
        "SORTBY",
        "score",
        "RETURN",
        str(len(returns)),
        *returns,
        "LIMIT",
        "0",
        str(k),
        "DIALECT",
        "2",
    )
    return _parse_search(raw)


async def list_user_memory_keys(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    statuses: tuple[str, ...] = ("active",),
    limit: int = 50,
) -> list[str]:
    """List a user's memory document keys with no vector query.

    Used by the inspection endpoint to show what is actually persisted in Redis.
    Still goes through build_filter, so it can only ever see one user's data.
    """
    filter_expr = build_filter(user_id=user_id, statuses=statuses)
    raw = await redis.execute_command(
        "FT.SEARCH",
        config.index_name,
        filter_expr,
        "NOCONTENT",
        "LIMIT",
        "0",
        str(limit),
        "DIALECT",
        "2",
    )
    # With NOCONTENT the reply is [count, key1, key2, ...].
    if not raw or len(raw) < 2:
        return []
    return [_decode(x) for x in raw[1:]]


def _parse_search(raw: list) -> list[VectorMatch]:
    matches: list[VectorMatch] = []
    # raw = [count, key1, [f, v, f, v, ...], key2, [...], ...]
    for i in range(1, len(raw), 2):
        key = _decode(raw[i])
        field_list = raw[i + 1]
        fields: dict[str, str] = {}
        for j in range(0, len(field_list), 2):
            fields[_decode(field_list[j])] = _decode(field_list[j + 1])
        score = float(fields.pop("score", "0"))
        matches.append(VectorMatch(memory_key=key, score=score, fields=fields))
    return matches


async def find_by_content_hash(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    content_hash: str,
    statuses: tuple[str, ...] = ("active",),
) -> list[str]:
    """Return keys of memories matching a user's exact content hash.

    Used for exact-duplicate detection. NOCONTENT returns only the keys.
    """
    parts = [
        "@user_id:{" + _escape_tag(user_id) + "}",
        "@content_hash:{" + _escape_tag(content_hash) + "}",
    ]
    if statuses:
        parts.append("@status:{" + "|".join(_escape_tag(s) for s in statuses) + "}")
    query = "(" + " ".join(parts) + ")"
    raw = await redis.execute_command(
        "FT.SEARCH", config.index_name, query, "NOCONTENT", "LIMIT", "0", "16", "DIALECT", "2"
    )
    # NOCONTENT result: [count, key1, key2, ...]
    return [_decode(key) for key in raw[1:]]


async def find_user_memory_ids(
    redis: Redis,
    config: VectorIndexConfig,
    *,
    user_id: str,
    statuses: tuple[str, ...] = ("active",),
    limit: int = 1000,
) -> list[str]:
    """Return memory_ids for a user (no vector search). Used by export/delete-all."""
    parts = ["@user_id:{" + _escape_tag(user_id) + "}"]
    if statuses:
        parts.append("@status:{" + "|".join(_escape_tag(s) for s in statuses) + "}")
    query = "(" + " ".join(parts) + ")"
    raw = await redis.execute_command(
        "FT.SEARCH",
        config.index_name,
        query,
        "RETURN",
        "1",
        "memory_id",
        "LIMIT",
        "0",
        str(limit),
        "DIALECT",
        "2",
    )
    ids: list[str] = []
    for i in range(1, len(raw), 2):
        field_list = raw[i + 1]
        for j in range(0, len(field_list), 2):
            if _decode(field_list[j]) == "memory_id":
                ids.append(_decode(field_list[j + 1]))
    return ids
