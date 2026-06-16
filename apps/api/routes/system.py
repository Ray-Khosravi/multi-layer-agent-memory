"""
System info endpoint (demo/verification support).

Exposes the *non-secret* active configuration so the UI can prove what the
running instance is actually wired to — real Claude vs mock, real local
embeddings vs deterministic, and the vector dimension. No API keys or
connection strings are ever returned.
"""

from fastapi import APIRouter
from sqlalchemy import delete as sql_delete
from sqlalchemy import select

from apps.api.dependencies import Context, CurrentUser
from core.exceptions import AuthorizationError, NotFoundError
from persistence.models.entities import MemoryAuditEventRow

router = APIRouter(prefix="/api/v1/system", tags=["system"])

# Profile keys that are bookkeeping, not user-facing facts.
_PROFILE_META = {"schema_version", "user_id", "version", "created_at", "updated_at"}


@router.get("/info")
async def system_info(context: Context) -> dict:
    settings = context.settings
    return {
        "app_env": settings.app.app_env,
        "llm": {
            "provider": settings.llm.llm_provider,
            "model": settings.llm.llm_model,
            "real": settings.llm.llm_provider != "mock",
        },
        "embedding": {
            "provider": settings.embedding.embedding_provider,
            "model": settings.embedding.embedding_model,
            "dimension": context.index_config.dimension,
            "real": settings.embedding.embedding_provider != "deterministic",
        },
        "vector_index": context.index_config.index_name,
    }


@router.get("/storage")
async def storage(context: Context, principal: CurrentUser) -> dict:
    """Show what is ACTUALLY persisted for the current user, read live from the
    real databases — RedisJSON (structured), the Redis vector store (long-term),
    and PostgreSQL (audit trail). Scoped to the authenticated user only."""
    user_id = principal

    # 1. Structured profile — RedisJSON document.
    profile = await context.profile_repo.get(user_id)
    structured = None
    if profile is not None:
        dump = profile.model_dump(mode="json")
        structured = {k: v for k, v in dump.items() if k not in _PROFILE_META}

    # 2. Long-term memories — Redis vector hashes (vector bytes omitted).
    memories = await context.memory_repo.list_for_user(user_id, limit=25)
    long_term = []
    for m in memories:
        md = m.model_dump(mode="json")
        long_term.append(
            {
                k: md.get(k)
                for k in (
                    "memory_id",
                    "content",
                    "memory_type",
                    "status",
                    "source_thread_id",
                    "created_at",
                )
            }
        )

    # 3. Audit trail — PostgreSQL rows.
    async with context.db.sessionmaker() as session:
        result = await session.execute(
            select(MemoryAuditEventRow)
            .where(MemoryAuditEventRow.user_id == user_id)
            .order_by(MemoryAuditEventRow.created_at.desc())
            .limit(12)
        )
        rows = result.scalars().all()
    audit = [
        {
            "operation": r.operation,
            "layer": r.memory_layer,
            "reason": r.reason,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]

    return {
        "structured_redis": structured,
        "long_term_redis": long_term,
        "audit_postgres": audit,
        "counts": {
            "long_term": len(long_term),
            "audit": len(audit),
        },
    }


@router.post("/reset")
async def reset(context: Context, principal: CurrentUser) -> dict:
    """Wipe the current user's persisted memory for a clean demo/recording.

    Clears the structured profile (Redis), all long-term memories (Redis), and
    the audit trail (PostgreSQL) for this user only. Disabled in production.
    Short-term threads are not touched — starting a New conversation is already
    a fresh thread.
    """
    if context.settings.app.app_env == "production":
        raise AuthorizationError("Reset is disabled in production")
    user_id = principal

    try:
        await context.profile_repo.delete(user_id, reason="demo reset")
        profile_deleted = True
    except NotFoundError:
        profile_deleted = False

    memories_deleted = await context.memory_repo.delete_all_for_user(user_id)

    async with context.db.sessionmaker() as session:
        result = await session.execute(
            sql_delete(MemoryAuditEventRow).where(MemoryAuditEventRow.user_id == user_id)
        )
        await session.commit()
        audit_deleted = int(getattr(result, "rowcount", 0) or 0)

    return {
        "reset": True,
        "profile_deleted": profile_deleted,
        "memories_deleted": memories_deleted,
        "audit_rows_deleted": audit_deleted,
    }
