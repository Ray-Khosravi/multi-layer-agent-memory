"""
Structured-memory audit interface (Instructions section 5, Phase 5).

Every change to a structured profile must be auditable. This module defines the
audit event shape and a Protocol any audit sink implements. Phase 5 ships an
in-memory sink; Phase 14 adds a PostgreSQL-backed sink with the same interface,
so the repository never needs to change.
"""

from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from core.clock import utc_now
from core.constants import ACTOR_TYPE_USER, MEMORY_LAYER_STRUCTURED
from core.ids import new_audit_id


class StructuredAuditEvent(BaseModel):
    """One recorded change to a structured profile.

    Mirrors the PostgreSQL `memory_audit_events` columns so the in-memory and
    database sinks store the same information.
    """

    model_config = ConfigDict(validate_assignment=True)

    audit_id: str = Field(default_factory=new_audit_id)
    user_id: str
    operation: str  # "create" | "patch" | "delete"
    memory_layer: str = Field(default=MEMORY_LAYER_STRUCTURED)
    before_json: dict[str, Any] | None = Field(default=None)
    after_json: dict[str, Any] | None = Field(default=None)
    reason: str = Field(default="")
    actor_type: str = Field(default=ACTOR_TYPE_USER)
    created_at: datetime = Field(default_factory=utc_now)


@runtime_checkable
class StructuredAuditSink(Protocol):
    """Anything that can durably record a structured audit event."""

    async def record(self, event: StructuredAuditEvent) -> None: ...


class InMemoryStructuredAudit:
    """Audit sink that keeps events in a list. For tests and Phase 5 only."""

    def __init__(self) -> None:
        self._events: list[StructuredAuditEvent] = []

    async def record(self, event: StructuredAuditEvent) -> None:
        self._events.append(event)

    @property
    def events(self) -> list[StructuredAuditEvent]:
        return list(self._events)

    def for_user(self, user_id: str) -> list[StructuredAuditEvent]:
        return [e for e in self._events if e.user_id == user_id]
