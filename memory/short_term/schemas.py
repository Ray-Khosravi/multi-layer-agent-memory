"""
Short-term memory message helpers (Phase 6).

Messages live inside the LangGraph state and are checkpointed by RedisSaver.
They are stored as plain JSON-serializable dicts (not Pydantic models) because
the checkpointer serializes the graph state; the Message model exists only to
validate and construct those dicts consistently.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from core.clock import utc_now

ROLE_USER = "user"
ROLE_ASSISTANT = "assistant"
ROLE_SYSTEM = "system"


class Message(BaseModel):
    """A single conversation message."""

    model_config = ConfigDict(validate_assignment=True)

    role: str
    content: str
    created_at: datetime = Field(default_factory=utc_now)


def make_message(role: str, content: str) -> dict[str, Any]:
    """Build a validated, JSON-serializable message dict for the graph state."""
    return Message(role=role, content=content).model_dump(mode="json")
