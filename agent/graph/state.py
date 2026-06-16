"""
Runtime LangGraph state (Phase 6 minimal; expanded in Phase 10).

This is the executable graph state, distinct from the full documented contract
in agent/schemas/agent.py. The key difference is the `messages` reducer:

    messages: Annotated[list[...], operator.add]

The reducer makes returning {"messages": [msg]} from a node APPEND to the
persisted list instead of replacing it. That is what lets a conversation
accumulate across multiple invocations of the same thread — each turn adds the
user message and the assistant reply to the checkpointed state.

Later phases grow this state with profile, retrieved memories, tool results,
etc. For now it holds only what the minimal short-term graph needs.
"""

import operator
from typing import Annotated, Any, TypedDict


class ConversationGraphState(TypedDict, total=False):
    # Identity — set by the caller on every invocation.
    user_id: str
    thread_id: str
    request_id: str

    # Conversation transcript. The reducer appends rather than replaces.
    messages: Annotated[list[dict[str, Any]], operator.add]
    conversation_summary: str | None

    # Memory working set (populated by the memory nodes each turn).
    structured_profile: dict[str, Any]
    retrieved_memories: list[dict[str, Any]]
    assembled_memory_context: str | None
    candidate_memories: list[dict[str, Any]]

    # Confirmation workflow (Phase 13).
    pending_confirmations: list[dict[str, Any]]
    pending_prompt: str | None
    confirmation_handled: bool

    # Intent / trip parameters.
    current_intent: str | None
    current_task: str | None
    origin: str | None
    destination: str | None

    # Workflow bookkeeping.
    workflow_status: str
    response_text: str | None
    # True when a dependency (e.g. long-term retrieval) was unavailable and the
    # turn proceeded with reduced memory.
    degraded_mode: bool
