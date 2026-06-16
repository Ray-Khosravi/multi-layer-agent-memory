"""Privacy and consent endpoints (Instructions section 16, Phase 15)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from apps.api.dependencies import Context, require_user_match
from memory.long_term.index import find_user_memory_ids
from memory.long_term.lifecycle import soft_delete
from persistence.models.entities import ConsentEventRow
from persistence.unit_of_work import UnitOfWork

router = APIRouter(prefix="/api/v1/users", tags=["consent"])
AuthorizedUser = Annotated[str, Depends(require_user_match)]

_CONSENT_TYPES = ("personalization", "long_term_memory")


class ConsentRequest(BaseModel):
    consent_type: str
    granted: bool


@router.get("/{user_id}/consent")
async def get_consent(user_id: AuthorizedUser, context: Context) -> dict:
    result: dict[str, bool | None] = {}
    async with UnitOfWork(context.db.sessionmaker) as uow:
        for consent_type in _CONSENT_TYPES:
            latest = await uow.consent.latest(user_id, consent_type)
            result[consent_type] = latest.granted if latest else None
    return {"consent": result}


@router.post("/{user_id}/consent")
async def set_consent(
    user_id: AuthorizedUser, body: ConsentRequest, context: Context
) -> dict[str, str]:
    async with UnitOfWork(context.db.sessionmaker) as uow:
        await uow.consent.record(
            ConsentEventRow(
                consent_event_id=uuid.uuid4().hex,
                user_id=user_id,
                consent_type=body.consent_type,
                granted=body.granted,
                source="api",
            )
        )
        await uow.commit()
    return {"status": "recorded"}


@router.post("/{user_id}/memory-export")
async def export_memories(user_id: AuthorizedUser, context: Context) -> dict:
    profile = await context.profile_repo.get(user_id)
    memory_ids = await find_user_memory_ids(
        context.redis_bytes_client, context.index_config, user_id=user_id
    )
    memories = []
    for memory_id in memory_ids:
        memory = await context.memory_repo.get(user_id=user_id, memory_id=memory_id)
        if memory is not None:
            memories.append({"memory_id": memory.memory_id, "content": memory.content})
    return {
        "profile": profile.model_dump(mode="json") if profile else None,
        "memories": memories,
    }


@router.post("/{user_id}/memory-delete-all")
async def delete_all_memories(user_id: AuthorizedUser, context: Context) -> dict:
    memory_ids = await find_user_memory_ids(
        context.redis_bytes_client, context.index_config, user_id=user_id
    )
    for memory_id in memory_ids:
        await soft_delete(
            context.redis_bytes_client,
            context.index_config,
            user_id=user_id,
            memory_id=memory_id,
        )
    return {"status": "deleted", "count": len(memory_ids)}
