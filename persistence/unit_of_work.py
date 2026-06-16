"""
Unit of Work (Phase 14).

Groups the repositories around a single session/transaction so several writes
commit together or roll back together. Use as an async context manager:

    async with UnitOfWork(db.sessionmaker) as uow:
        await uow.users.create(user_id="u1")
        await uow.commit()
"""

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from persistence.repositories import (
    ConsentRepository,
    IdempotencyRepository,
    MemoryAuditRepository,
    ToolExecutionRepository,
    TripDraftRepository,
    UserRepository,
)


class UnitOfWork:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> "UnitOfWork":
        self._session = self._sessionmaker()
        self.users = UserRepository(self._session)
        self.trips = TripDraftRepository(self._session)
        self.tool_executions = ToolExecutionRepository(self._session)
        self.memory_audit = MemoryAuditRepository(self._session)
        self.consent = ConsentRepository(self._session)
        self.idempotency = IdempotencyRepository(self._session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._session is not None
        try:
            if exc_type is not None:
                await self._session.rollback()
        finally:
            await self._session.close()

    async def commit(self) -> None:
        assert self._session is not None
        await self._session.commit()

    async def rollback(self) -> None:
        assert self._session is not None
        await self._session.rollback()
