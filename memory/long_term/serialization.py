"""
Serialize a LongTermMemory to/from a Redis hash (Phase 8).

Datetimes are stored as epoch seconds so RediSearch NUMERIC fields can sort and
filter on them. Two sentinels keep the schema simple:

  * expires_at = FAR_FUTURE_EPOCH means "never expires" (so the @expires_at
    range filter always includes it).
  * last_accessed_at = 0 means "never accessed".

Lists and dicts (source_message_ids, metadata) are stored as JSON strings.
The embedding is stored as raw float32 bytes by encode_vector.
"""

from datetime import UTC, datetime
from typing import Any

import orjson

from memory.long_term.index import encode_vector
from memory.long_term.schema import (
    LongTermMemory,
    MemoryStatus,
    MemoryType,
    TaskType,
)

# Year 2286 — effectively "no expiry" for our purposes.
FAR_FUTURE_EPOCH = 9_999_999_999.0


def _decode(value: object) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def memory_to_mapping(
    memory: LongTermMemory, embedding: list[float], *, dimension: int
) -> dict[str | bytes, bytes | float | int | str]:
    """Build the Redis hash mapping for a memory, including its vector."""
    return {
        "schema_version": memory.schema_version,
        "memory_id": memory.memory_id,
        "user_id": memory.user_id,
        "content": memory.content,
        "memory_type": memory.memory_type.value,
        "status": memory.status.value,
        "task_type": memory.task_type.value,
        "importance": memory.importance,
        "confidence": memory.confidence,
        "created_at": memory.created_at.timestamp(),
        "updated_at": memory.updated_at.timestamp(),
        "last_accessed_at": (memory.last_accessed_at.timestamp() if memory.last_accessed_at else 0),
        "access_count": memory.access_count,
        "expires_at": (memory.expires_at.timestamp() if memory.expires_at else FAR_FUTURE_EPOCH),
        "version": memory.version,
        "content_hash": memory.content_hash,
        "source_thread_id": memory.source_thread_id or "",
        "source_message_ids": orjson.dumps(memory.source_message_ids).decode(),
        "metadata": orjson.dumps(memory.metadata).decode(),
        "embedding": encode_vector(embedding, dimension),
    }


def memory_from_hash(raw: dict[Any, Any]) -> LongTermMemory:
    """Reconstruct a LongTermMemory from a raw HGETALL result (bytes keys/values).

    The embedding field is skipped — retrieval does not need the vector back.
    """
    fields: dict[str, str] = {}
    for key, value in raw.items():
        key_str = _decode(key)
        if key_str == "embedding":
            continue
        fields[key_str] = _decode(value)

    expires_epoch = float(fields["expires_at"])
    last_accessed_epoch = float(fields["last_accessed_at"])

    return LongTermMemory(
        schema_version=fields["schema_version"],
        memory_id=fields["memory_id"],
        user_id=fields["user_id"],
        content=fields["content"],
        memory_type=MemoryType(fields["memory_type"]),
        status=MemoryStatus(fields["status"]),
        task_type=TaskType(fields["task_type"]),
        importance=float(fields["importance"]),
        confidence=float(fields["confidence"]),
        created_at=datetime.fromtimestamp(float(fields["created_at"]), UTC),
        updated_at=datetime.fromtimestamp(float(fields["updated_at"]), UTC),
        last_accessed_at=(
            datetime.fromtimestamp(last_accessed_epoch, UTC) if last_accessed_epoch > 0 else None
        ),
        access_count=int(fields["access_count"]),
        expires_at=(
            datetime.fromtimestamp(expires_epoch, UTC) if expires_epoch < FAR_FUTURE_EPOCH else None
        ),
        version=int(fields["version"]),
        content_hash=fields["content_hash"],
        source_thread_id=fields["source_thread_id"] or None,
        source_message_ids=orjson.loads(fields["source_message_ids"]),
        metadata=orjson.loads(fields["metadata"]),
    )
