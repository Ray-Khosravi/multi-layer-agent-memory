"""
LangGraph workflow state (Instructions section 11).

This TypedDict is the shape of the state object that flows through every graph
node. `total=False` means every key is optional, so nodes can populate only the
slices they own. The actual graph wiring arrives in Phase 6 (minimal) and
Phase 10 (full); here we only fix the contract.

A TypedDict (not a Pydantic model) is used because LangGraph's checkpointer
serializes plain dicts efficiently and merges partial node updates by key.
"""

from typing import Any, TypedDict


class TravelAgentState(TypedDict, total=False):
    # --- Identity (always set by the API before invocation) ---
    user_id: str
    thread_id: str
    request_id: str

    # --- Conversation ---
    messages: list[dict[str, Any]]
    conversation_summary: str | None

    # --- Intent / workflow ---
    current_intent: str | None
    current_task: str | None
    workflow_status: str

    # --- Trip parameters extracted from the conversation ---
    origin: str | None
    destination: str | None
    departure_date: str | None
    return_date: str | None

    # --- Working context ---
    current_constraints: dict[str, Any]
    structured_profile: dict[str, Any]
    retrieved_memories: list[dict[str, Any]]
    assembled_memory_context: str | None

    # --- Memory + tool bookkeeping ---
    pending_confirmations: list[dict[str, Any]]
    candidate_memories: list[dict[str, Any]]
    completed_tool_calls: list[dict[str, Any]]
    errors: list[str]

    # --- Output ---
    response_text: str | None


# Workflow status constants, kept here so nodes and tests agree on the values.
class WorkflowStatus:
    STARTED = "started"
    GATHERING_INFO = "gathering_info"
    SEARCHING = "searching"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    RESPONDING = "responding"
    COMPLETED = "completed"
    ERROR = "error"
