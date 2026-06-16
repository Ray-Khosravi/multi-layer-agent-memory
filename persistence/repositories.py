"""
Async repositories over the PostgreSQL models (Phase 14).

Each repository takes an AsyncSession and exposes focused operations. They do
NOT commit — the caller (UnitOfWork or the audit sink) owns the transaction
boundary, so several writes can share one commit.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.clock import utc_now
from persistence.models.entities import (
    ConsentEventRow,
    MemoryAuditEventRow,
    RequestIdempotencyRow,
    ToolExecutionRow,
    TripDraftRow,
    User,
)


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: str) -> User | None:
        return await self._session.get(User, user_id)

    async def create(
        self,
        *,
        user_id: str,
        display_name: str | None = None,
        external_subject: str | None = None,
    ) -> User:
        user = User(user_id=user_id, display_name=display_name, external_subject=external_subject)
        self._session.add(user)
        return user

    async def get_or_create(self, user_id: str) -> User:
        existing = await self.get(user_id)
        if existing is not None:
            return existing
        return await self.create(user_id=user_id)


class TripDraftRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(self, row: TripDraftRow) -> TripDraftRow:
        merged = await self._session.merge(row)
        return merged

    async def get(self, trip_id: str) -> TripDraftRow | None:
        return await self._session.get(TripDraftRow, trip_id)


class ToolExecutionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, row: ToolExecutionRow) -> None:
        self._session.add(row)

    async def for_user(self, user_id: str) -> list[ToolExecutionRow]:
        result = await self._session.execute(
            select(ToolExecutionRow).where(ToolExecutionRow.user_id == user_id)
        )
        return list(result.scalars().all())


class MemoryAuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, row: MemoryAuditEventRow) -> None:
        self._session.add(row)

    async def for_user(self, user_id: str) -> list[MemoryAuditEventRow]:
        result = await self._session.execute(
            select(MemoryAuditEventRow)
            .where(MemoryAuditEventRow.user_id == user_id)
            .order_by(MemoryAuditEventRow.created_at)
        )
        return list(result.scalars().all())


class ConsentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, row: ConsentEventRow) -> None:
        self._session.add(row)

    async def latest(self, user_id: str, consent_type: str) -> ConsentEventRow | None:
        result = await self._session.execute(
            select(ConsentEventRow)
            .where(
                ConsentEventRow.user_id == user_id,
                ConsentEventRow.consent_type == consent_type,
            )
            .order_by(ConsentEventRow.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()


class IdempotencyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, key: str) -> RequestIdempotencyRow | None:
        return await self._session.get(RequestIdempotencyRow, key)

    async def put(
        self,
        *,
        key: str,
        user_id: str | None,
        request_hash: str | None,
        response_json: dict[str, Any] | None,
        status: str,
        expires_at: datetime | None = None,
    ) -> RequestIdempotencyRow:
        row = RequestIdempotencyRow(
            idempotency_key=key,
            user_id=user_id,
            request_hash=request_hash,
            response_json=response_json,
            status=status,
            created_at=utc_now(),
            expires_at=expires_at,
        )
        merged = await self._session.merge(row)
        return merged
