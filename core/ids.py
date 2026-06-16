"""
Identifier generation.

We use ULIDs for entity IDs because they are:
  * sortable by creation time (lexicographically), and
  * collision-resistant without coordination.

This matters for memory records, where time ordering helps recency logic and
audit readability. Request IDs use a short uuid4 hex for log correlation.

All generators are thin wrappers so call sites read clearly (new_memory_id())
rather than scattering ulid/uuid calls everywhere, and so tests can monkeypatch
one place if deterministic IDs are ever needed.
"""

import uuid

from ulid import ULID


def _new_ulid() -> str:
    """Return a new ULID as a 26-character string."""
    return str(ULID())


def new_memory_id() -> str:
    """ID for a long-term memory record."""
    return f"mem_{_new_ulid()}"


def new_request_id() -> str:
    """Correlation ID for a single inbound request."""
    return f"req_{uuid.uuid4().hex}"


def new_thread_id() -> str:
    """ID for a conversation thread (short-term memory scope)."""
    return f"thr_{_new_ulid()}"


def new_user_id() -> str:
    """ID for a user (used by seed scripts and tests; real users come from auth)."""
    return f"usr_{_new_ulid()}"


def new_trip_id() -> str:
    """ID for a trip draft."""
    return f"trip_{_new_ulid()}"


def new_audit_id() -> str:
    """ID for an audit event."""
    return f"aud_{_new_ulid()}"


def new_execution_id() -> str:
    """ID for a tool execution record."""
    return f"exec_{_new_ulid()}"
