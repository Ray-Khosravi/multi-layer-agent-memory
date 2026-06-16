"""
Conditional routing for the conversation graph (Phase 10).

Keeps branching logic out of the nodes. For now the only branch decides whether
the conversation is long enough to summarize before finishing.
"""

from typing import Literal

from agent.graph.state import ConversationGraphState

SUMMARIZATION_THRESHOLD_DEFAULT = 20


def route_after_confirmation(
    state: ConversationGraphState,
) -> Literal["classify_request", "validate_response"]:
    """If a pending confirmation was handled this turn, skip the normal flow."""
    if state.get("confirmation_handled"):
        return "validate_response"
    return "classify_request"


def route_after_persist(
    state: ConversationGraphState,
) -> Literal["summarize_conversation", "validate_response"]:
    """Summarize first if the transcript has grown past the threshold."""
    messages = state.get("messages", [])
    if len(messages) > SUMMARIZATION_THRESHOLD_DEFAULT:
        return "summarize_conversation"
    return "validate_response"
