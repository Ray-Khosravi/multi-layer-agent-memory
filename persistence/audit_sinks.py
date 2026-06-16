"""
PostgreSQL-backed audit sinks (Phase 14).

These implement the SAME protocols the in-memory sinks do (StructuredAuditSink,
ToolAuditSink), so the structured repository and tool service can write audit to
PostgreSQL without any change.

Consistency note (Instructions section 14): Redis and PostgreSQL cannot share
one transaction. The chosen strategy is "Redis first, then audit": the memory
write to Redis is the source of truth; the audit write follows. If the audit
write fails, we raise so the caller can decide (retry / outbox) rather than
silently losing the record. A durable outbox is a later sub-phase; for now the
failure is surfaced, never swallowed.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from memory.structured.audit import StructuredAuditEvent
from persistence.models.entities import MemoryAuditEventRow, ToolExecutionRow
from tools.audit import ToolExecutionRecord


class PostgresStructuredAudit:
    """Writes structured-memory audit events to memory_audit_events."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def record(self, event: StructuredAuditEvent) -> None:
        row = MemoryAuditEventRow(
            audit_id=event.audit_id,
            memory_id=None,
            user_id=event.user_id,
            thread_id=None,
            operation=event.operation,
            memory_layer=event.memory_layer,
            before_json=event.before_json,
            after_json=event.after_json,
            reason=event.reason,
            source_message_ids=None,
            actor_type=event.actor_type,
            created_at=event.created_at,
        )
        async with self._sessionmaker() as session:
            session.add(row)
            await session.commit()


class PostgresToolAudit:
    """Writes tool execution records to tool_executions."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def record(self, record: ToolExecutionRecord) -> None:
        row = ToolExecutionRow(
            execution_id=record.execution_id,
            request_id=record.request_id,
            user_id=record.user_id,
            thread_id=record.thread_id,
            tool_name=record.tool_name,
            input_json=record.input_summary or None,
            output_json=None,
            status=record.status.value,
            error_type=record.error_type,
            duration_ms=record.duration_ms,
            idempotency_key=record.idempotency_key,
            started_at=record.started_at,
            completed_at=record.completed_at,
        )
        async with self._sessionmaker() as session:
            session.add(row)
            await session.commit()
