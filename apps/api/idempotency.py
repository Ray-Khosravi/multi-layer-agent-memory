"""
Idempotency helper (Instructions section 20.3, Phase 15).

If a request carries an Idempotency-Key that was already completed, the stored
response is returned and the side effect is NOT repeated. Otherwise the work
runs and its response is recorded under the key.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from apps.api.context import AppContext
from persistence.unit_of_work import UnitOfWork


async def run_idempotent(
    context: AppContext,
    *,
    key: str | None,
    user_id: str,
    operation: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    if not key:
        return await operation()

    async with UnitOfWork(context.db.sessionmaker) as uow:
        existing = await uow.idempotency.get(key)
        if existing is not None and existing.status == "completed":
            return existing.response_json or {}

    result = await operation()

    async with UnitOfWork(context.db.sessionmaker) as uow:
        await uow.idempotency.put(
            key=key,
            user_id=user_id,
            request_hash=None,
            response_json=result,
            status="completed",
        )
        await uow.commit()
    return result
