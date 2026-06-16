"""
Short-term retention policy (Instructions section 7.1, Phase 6).

The RedisSaver TTL config is expressed in MINUTES, while our settings use
SHORT_TERM_MEMORY_TTL_SECONDS. This module converts between the two and builds
the ttl dict the checkpointer expects:

    {"default_ttl": <minutes>, "refresh_on_read": <bool>}

`refresh_on_read` extends a conversation's life whenever it is read, so an
actively used thread does not expire mid-conversation.
"""

from typing import Any


def ttl_minutes_from_seconds(seconds: int) -> int:
    """Convert a seconds TTL to whole minutes (minimum 1)."""
    if seconds <= 0:
        raise ValueError("TTL seconds must be positive")
    return max(1, round(seconds / 60))


def build_checkpointer_ttl_config(
    *, ttl_seconds: int, refresh_on_read: bool = True
) -> dict[str, Any]:
    """Build the ttl dict accepted by AsyncRedisSaver."""
    return {
        "default_ttl": ttl_minutes_from_seconds(ttl_seconds),
        "refresh_on_read": refresh_on_read,
    }
