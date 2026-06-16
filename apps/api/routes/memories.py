"""Long-term memory endpoints (Instructions section 16, Phase 15)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from apps.api.dependencies import Context, require_user_match
from core.constants import MAX_MEMORY_CONTENT_CHARS
from core.exceptions import NotFoundError
from memory.long_term.lifecycle import soft_delete
from memory.long_term.schema import LongTermMemory, MemoryType

router = APIRouter(prefix="/api/v1/users", tags=["memories"])
AuthorizedUser = Annotated[str, Depends(require_user_match)]


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_MEMORY_CONTENT_CHARS)
    memory_type: MemoryType = MemoryType.PREFERENCE
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class MemorySearchRequest(BaseModel):
    query: str = Field(min_length=1)
    k: int = Field(default=10, ge=1, le=50)
    memory_types: list[MemoryType] | None = None


def _serialize(memory: LongTermMemory) -> dict:
    return {
        "memory_id": memory.memory_id,
        "content": memory.content,
        "memory_type": memory.memory_type.value,
        "importance": memory.importance,
        "confidence": memory.confidence,
        "status": memory.status.value,
        "created_at": memory.created_at.isoformat(),
    }


@router.get("/{user_id}/memories")
async def list_memories(
    user_id: AuthorizedUser, context: Context, query: str = "preferences", k: int = 10
) -> dict:
    memories = await context.memory_repo.retrieve(query=query, user_id=user_id, k=k)
    return {"memories": [_serialize(m) for m in memories]}


@router.post("/{user_id}/memories", status_code=201)
async def create_memory(
    user_id: AuthorizedUser, body: MemoryCreateRequest, context: Context
) -> dict:
    memory = LongTermMemory(
        user_id=user_id,
        content=body.content,
        memory_type=body.memory_type,
        importance=body.importance,
        confidence=body.confidence,
    )
    result = await context.memory_repo.add(memory)
    return {"action": result.action.value, "memory_id": result.memory_id}


@router.post("/{user_id}/memories/search")
async def search_memories(
    user_id: AuthorizedUser, body: MemorySearchRequest, context: Context
) -> dict:
    types = [t.value for t in body.memory_types] if body.memory_types else None
    ranked = await context.memory_repo.retrieve_ranked(
        query=body.query, user_id=user_id, k=body.k, memory_types=types
    )
    return {
        "results": [
            {**_serialize(sm.memory), "similarity": sm.similarity, "score": sm.score}
            for sm in ranked
        ]
    }


@router.delete("/{user_id}/memories/{memory_id}")
async def delete_memory(
    user_id: AuthorizedUser, memory_id: str, context: Context
) -> dict[str, str]:
    existing = await context.memory_repo.get(user_id=user_id, memory_id=memory_id)
    if existing is None:
        raise NotFoundError("Memory not found", details={"memory_id": memory_id})
    await soft_delete(
        context.redis_bytes_client,
        context.index_config,
        user_id=user_id,
        memory_id=memory_id,
    )
    return {"status": "deleted", "memory_id": memory_id}
