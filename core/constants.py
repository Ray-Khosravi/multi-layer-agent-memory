"""
Application-wide constants.

Centralizing these prevents magic strings from leaking across modules.
Anything that is configurable belongs in core.config, not here. This file is
only for values that are structural (key layouts, header names, schema versions).
"""

from typing import Final

# --- Schema versions -------------------------------------------------------
# Bump these when the on-disk shape of a record changes incompatibly.
STRUCTURED_PROFILE_SCHEMA_VERSION: Final[str] = "1.0"
LONG_TERM_MEMORY_SCHEMA_VERSION: Final[str] = "1.0"

# --- Redis key layout ------------------------------------------------------
# Structured profile is a single RedisJSON document per user.
STRUCTURED_PROFILE_KEY_TEMPLATE: Final[str] = "profile:{user_id}"
# Long-term memory hash keys are prefixed; the vector index scans this prefix.
LONG_TERM_MEMORY_KEY_TEMPLATE: Final[str] = "memory:{memory_id}"
# LangGraph checkpoints use the checkpointer's own namespace; we only set the
# thread key here for ownership lookups.
THREAD_OWNER_KEY_TEMPLATE: Final[str] = "thread_owner:{thread_id}"

# --- Request / header names ------------------------------------------------
HEADER_REQUEST_ID: Final[str] = "X-Request-ID"
HEADER_IDEMPOTENCY_KEY: Final[str] = "Idempotency-Key"
# Development-only identity header. The production auth boundary (Phase 17)
# replaces trust in this header with a real authenticated principal.
HEADER_DEV_USER_ID: Final[str] = "X-Dev-User-ID"

# --- Limits / guards -------------------------------------------------------
# Hard ceiling on a single user message, independent of model context limits.
MAX_USER_MESSAGE_CHARS: Final[int] = 8_000
# Hard ceiling on memory content length stored in long-term memory.
MAX_MEMORY_CONTENT_CHARS: Final[int] = 2_000
# Upper bound on how many memories a single write pipeline call may persist.
MAX_MEMORIES_PER_WRITE: Final[int] = 10

# --- Actor types (used in audit records) -----------------------------------
ACTOR_TYPE_USER: Final[str] = "user"
ACTOR_TYPE_SYSTEM: Final[str] = "system"
ACTOR_TYPE_AGENT: Final[str] = "agent"

# --- Memory layer labels (used in audit + context provenance) --------------
MEMORY_LAYER_SHORT_TERM: Final[str] = "short_term"
MEMORY_LAYER_LONG_TERM: Final[str] = "long_term"
MEMORY_LAYER_STRUCTURED: Final[str] = "structured"

# --- Sensitive structured-profile fields requiring explicit confirmation ----
# These must never be written from inferred LLM output alone.
SENSITIVE_PROFILE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "loyalty_programs",
        "legal_name",
        "email",
        "phone",
        "accessibility_needs",
    }
)

# --- Fields the system must never store (initial project scope) ------------
FORBIDDEN_PROFILE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "passport_number",
        "payment_card",
        "password",
        "auth_secret",
    }
)
