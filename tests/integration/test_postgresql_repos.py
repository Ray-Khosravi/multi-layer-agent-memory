"""
Integration tests for the PostgreSQL persistence layer (Phase 14).

Requires a live PostgreSQL (`docker compose up -d`). Tables are created at setup
and dropped at teardown; tests use unique ids.
"""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy.exc import SQLAlchemyError

from memory.structured.audit import StructuredAuditEvent
from persistence.audit_sinks import PostgresStructuredAudit, PostgresToolAudit
from persistence.database import Database
from persistence.models.entities import ConsentEventRow, TripDraftRow
from persistence.unit_of_work import UnitOfWork
from tools.audit import ToolExecutionRecord
from tools.errors import ToolExecutionStatus

pytestmark = pytest.mark.integration

POSTGRES_URL = os.environ.get(
    "TEST_POSTGRES_URL", "postgresql+asyncpg://memora:memora@localhost:5432/memora"
)


@pytest_asyncio.fixture
async def db() -> AsyncIterator[Database]:
    database = Database(POSTGRES_URL)
    try:
        await database.ping()
    except (OSError, SQLAlchemyError):
        await database.dispose()
        pytest.skip("PostgreSQL is not available; run `docker compose up -d`")
    await database.create_all()
    yield database
    await database.drop_all()
    await database.dispose()


@pytest.mark.asyncio
async def test_user_create_and_get(db: Database) -> None:
    uid = f"u_{uuid.uuid4().hex[:8]}"
    async with UnitOfWork(db.sessionmaker) as uow:
        await uow.users.create(user_id=uid, display_name="Alice")
        await uow.commit()
    async with UnitOfWork(db.sessionmaker) as uow:
        user = await uow.users.get(uid)
        assert user is not None
        assert user.display_name == "Alice"


@pytest.mark.asyncio
async def test_uncommitted_work_does_not_persist(db: Database) -> None:
    uid = f"u_{uuid.uuid4().hex[:8]}"
    async with UnitOfWork(db.sessionmaker) as uow:
        await uow.users.create(user_id=uid)
        # No commit -> rolled back on context exit.
    async with UnitOfWork(db.sessionmaker) as uow:
        assert await uow.users.get(uid) is None


@pytest.mark.asyncio
async def test_idempotency_put_and_get(db: Database) -> None:
    key = f"idem-{uuid.uuid4().hex[:8]}"
    async with UnitOfWork(db.sessionmaker) as uow:
        await uow.idempotency.put(
            key=key,
            user_id="u1",
            request_hash="h",
            response_json={"ok": True},
            status="completed",
        )
        await uow.commit()
    async with UnitOfWork(db.sessionmaker) as uow:
        row = await uow.idempotency.get(key)
        assert row is not None
        assert row.status == "completed"
        assert row.response_json == {"ok": True}


@pytest.mark.asyncio
async def test_trip_draft_upsert(db: Database) -> None:
    trip_id = f"trip_{uuid.uuid4().hex[:8]}"
    async with UnitOfWork(db.sessionmaker) as uow:
        await uow.trips.upsert(
            TripDraftRow(trip_id=trip_id, user_id="u1", status="created", origin="YYZ")
        )
        await uow.commit()
    async with UnitOfWork(db.sessionmaker) as uow:
        trip = await uow.trips.get(trip_id)
        assert trip is not None
        assert trip.origin == "YYZ"


@pytest.mark.asyncio
async def test_consent_record_and_latest(db: Database) -> None:
    uid = f"u_{uuid.uuid4().hex[:8]}"
    async with UnitOfWork(db.sessionmaker) as uow:
        await uow.consent.record(
            ConsentEventRow(
                consent_event_id=uuid.uuid4().hex,
                user_id=uid,
                consent_type="long_term_memory",
                granted=True,
                source="api",
            )
        )
        await uow.commit()
    async with UnitOfWork(db.sessionmaker) as uow:
        latest = await uow.consent.latest(uid, "long_term_memory")
        assert latest is not None
        assert latest.granted is True


@pytest.mark.asyncio
async def test_structured_audit_sink_persists(db: Database) -> None:
    uid = f"u_{uuid.uuid4().hex[:8]}"
    sink = PostgresStructuredAudit(db.sessionmaker)
    await sink.record(
        StructuredAuditEvent(
            user_id=uid, operation="create", after_json={"preferred_language": "en"}
        )
    )
    async with UnitOfWork(db.sessionmaker) as uow:
        events = await uow.memory_audit.for_user(uid)
        assert len(events) == 1
        assert events[0].operation == "create"
        assert events[0].after_json == {"preferred_language": "en"}


@pytest.mark.asyncio
async def test_tool_audit_sink_persists(db: Database) -> None:
    uid = f"u_{uuid.uuid4().hex[:8]}"
    sink = PostgresToolAudit(db.sessionmaker)
    await sink.record(
        ToolExecutionRecord(
            tool_name="search_flights",
            user_id=uid,
            status=ToolExecutionStatus.SUCCEEDED,
            duration_ms=12.5,
        )
    )
    async with UnitOfWork(db.sessionmaker) as uow:
        rows = await uow.tool_executions.for_user(uid)
        assert len(rows) == 1
        assert rows[0].tool_name == "search_flights"
        assert rows[0].status == "succeeded"
