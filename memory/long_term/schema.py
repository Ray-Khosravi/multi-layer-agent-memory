"""
Long-term memory domain model and enums.

This is the in-application shape of a single long-term memory record. How it is
stored in Redis (hash fields, vector bytes) is a separate concern handled by the
repository in Phase 8. Here we only define the validated domain object.
"""

import hashlib
import re
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.clock import utc_now
from core.constants import (
    LONG_TERM_MEMORY_SCHEMA_VERSION,
    MAX_MEMORY_CONTENT_CHARS,
)
from core.ids import new_memory_id


class MemoryType(StrEnum):
    """The category of a long-term memory (Instructions section 7.2)."""

    PREFERENCE = "preference"
    EPISODIC = "episodic"
    CONVERSATION_SUMMARY = "conversation_summary"
    TOOL_OBSERVATION = "tool_observation"
    DECISION = "decision"
    FEEDBACK = "feedback"
    CONSTRAINT = "constraint"
    TRAVEL_HISTORY = "travel_history"


class MemoryStatus(StrEnum):
    """Lifecycle state of a memory (Instructions section 7.2).

    Only ACTIVE memories are returned by retrieval. The others are kept for
    audit/history but filtered out of results.
    """

    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DELETED = "deleted"
    EXPIRED = "expired"
    PENDING_REVIEW = "pending_review"


class TaskType(StrEnum):
    """The travel task a memory is most relevant to. Used for optional
    task-relevance filtering during retrieval."""

    FLIGHT_SEARCH = "flight_search"
    HOTEL_SEARCH = "hotel_search"
    TRIP_PLANNING = "trip_planning"
    GENERAL = "general"


# Statuses that retrieval is allowed to return. Centralized so every query
# uses the same definition of "visible".
RETRIEVABLE_STATUSES: frozenset[MemoryStatus] = frozenset({MemoryStatus.ACTIVE})


def normalize_content(content: str) -> str:
    """Normalize memory text for hashing and exact-duplicate detection.

    Lowercases, collapses whitespace, and strips surrounding spaces so that
    "I prefer  Aisle seats " and "i prefer aisle seats" hash identically.
    """
    return re.sub(r"\s+", " ", content.strip().lower())


def compute_content_hash(content: str) -> str:
    """Stable SHA-256 hash of normalized content for exact-duplicate checks."""
    normalized = normalize_content(content)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class LongTermMemory(BaseModel):
    """A single semantically-retrievable memory belonging to one user.

    Required fields mirror Instructions section 7.2. `embedding` is optional in
    the domain object because it is computed by the embedding provider before
    persistence; a memory may exist transiently before its vector is attached.
    """

    model_config = ConfigDict(use_enum_values=False, validate_assignment=True)

    schema_version: str = Field(default=LONG_TERM_MEMORY_SCHEMA_VERSION)
    memory_id: str = Field(default_factory=new_memory_id)
    user_id: str

    content: str = Field(min_length=1, max_length=MAX_MEMORY_CONTENT_CHARS)
    memory_type: MemoryType

    # Vector is attached just before write; None until then.
    embedding: list[float] | None = Field(default=None)

    # Provenance: which conversation and messages produced this memory.
    source_thread_id: str | None = Field(default=None)
    source_message_ids: list[str] = Field(default_factory=list)

    task_type: TaskType = Field(default=TaskType.GENERAL)

    # Range 0.0 to 1.0. importance drives pruning/ranking; confidence drives trust.
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    last_accessed_at: datetime | None = Field(default=None)
    access_count: int = Field(default=0, ge=0)
    expires_at: datetime | None = Field(default=None)

    status: MemoryStatus = Field(default=MemoryStatus.ACTIVE)
    version: int = Field(default=1, ge=1)

    # Filled from content if not supplied.
    content_hash: str = Field(default="")

    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("content_hash", mode="before")
    @classmethod
    def _default_hash_blank(cls, v: str | None) -> str:
        # Allow callers to omit content_hash; we backfill in model_post_init.
        return v or ""

    def model_post_init(self, __context: Any) -> None:
        # Backfill the content hash from the (already validated) content if the
        # caller did not provide one. This keeps exact-dedup consistent.
        if not self.content_hash:
            # Bypass validate_assignment recursion by setting via __dict__.
            object.__setattr__(self, "content_hash", compute_content_hash(self.content))

    def is_retrievable(self) -> bool:
        """True if this memory should appear in retrieval results."""
        return self.status in RETRIEVABLE_STATUSES

    def is_expired(self, *, now: datetime | None = None) -> bool:
        """True if the memory has an expiry in the past."""
        if self.expires_at is None:
            return False
        return (now or utc_now()) >= self.expires_at
