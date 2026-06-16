"""
Tool execution audit (Instructions section 15, Phase 11).

Every tool execution — success or failure — produces a record. The in-memory
sink is used now; a PostgreSQL sink with the same interface arrives in Phase 14.
Recording failures is as important as recording successes: it proves a failed
tool did NOT silently succeed.
"""

from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from core.clock import utc_now
from core.ids import new_execution_id
from tools.errors import ToolExecutionStatus


class ToolExecutionRecord(BaseModel):
    """One tool execution, mirroring the PostgreSQL tool_executions columns."""

    model_config = ConfigDict(validate_assignment=True)

    execution_id: str = Field(default_factory=new_execution_id)
    tool_name: str
    user_id: str | None = None
    thread_id: str | None = None
    request_id: str | None = None
    status: ToolExecutionStatus
    error_type: str | None = None
    duration_ms: float = 0.0
    idempotency_key: str | None = None
    input_summary: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None


@runtime_checkable
class ToolAuditSink(Protocol):
    async def record(self, record: ToolExecutionRecord) -> None: ...


class InMemoryToolAudit:
    def __init__(self) -> None:
        self._records: list[ToolExecutionRecord] = []

    async def record(self, record: ToolExecutionRecord) -> None:
        self._records.append(record)

    @property
    def records(self) -> list[ToolExecutionRecord]:
        return list(self._records)

    def for_tool(self, tool_name: str) -> list[ToolExecutionRecord]:
        return [r for r in self._records if r.tool_name == tool_name]
