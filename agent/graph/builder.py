"""
Minimal short-term conversation graph (Phase 6).

    START -> append_message -> generate_deterministic_response -> END

This graph does no LLM work yet. It proves the short-term memory plumbing:
a message goes in, a deterministic reply comes out, and the whole transcript is
checkpointed per thread by RedisSaver. Phase 10 replaces the deterministic node
with the full memory-aware workflow.
"""

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agent.graph.nodes import WorkflowNodes
from agent.graph.routing import route_after_confirmation, route_after_persist
from agent.graph.state import ConversationGraphState
from agent.schemas.agent import WorkflowStatus
from memory.short_term.schemas import ROLE_ASSISTANT, ROLE_USER, make_message


def append_message_node(state: ConversationGraphState) -> dict[str, Any]:
    """Mark that we received the user's turn.

    The user message is appended to `messages` by the reducer when it arrives in
    the input, so this node only updates workflow bookkeeping.
    """
    return {"workflow_status": WorkflowStatus.RESPONDING}


def generate_deterministic_response_node(
    state: ConversationGraphState,
) -> dict[str, Any]:
    """Produce a fixed, predictable reply and append it to the transcript."""
    messages = state.get("messages", [])
    last_user = next(
        (m["content"] for m in reversed(messages) if m.get("role") == ROLE_USER),
        "",
    )
    user_turns = sum(1 for m in messages if m.get("role") == ROLE_USER)
    reply = f'Received: "{last_user}". This conversation has {user_turns} user message(s).'
    return {
        "messages": [make_message(ROLE_ASSISTANT, reply)],
        "response_text": reply,
        "workflow_status": WorkflowStatus.COMPLETED,
    }


def build_short_term_graph(checkpointer: Any) -> CompiledStateGraph:
    """Compile the minimal graph with the given RedisSaver checkpointer."""
    graph = StateGraph(ConversationGraphState)
    graph.add_node("append_message", append_message_node)
    graph.add_node("generate_deterministic_response", generate_deterministic_response_node)
    graph.add_edge(START, "append_message")
    graph.add_edge("append_message", "generate_deterministic_response")
    graph.add_edge("generate_deterministic_response", END)
    return graph.compile(checkpointer=checkpointer)


def build_conversation_graph(nodes: WorkflowNodes, checkpointer: Any) -> CompiledStateGraph:
    """Compile the full memory-aware conversation graph (Phase 10).

    Flow:
        load_structured_profile -> retrieve_long_term_memories ->
        assemble_context -> apply_pending_confirmation ->
          (handled? -> validate_response)
          (else -> classify_request -> extract_trip_requirements ->
                   evaluate_memory_candidates -> request_confirmation ->
                   generate_response -> persist_memory_updates ->
                   (summarize?) -> validate_response) -> END
    """
    graph = StateGraph(ConversationGraphState)

    graph.add_node("load_structured_profile", nodes.load_structured_profile)
    graph.add_node("retrieve_long_term_memories", nodes.retrieve_long_term_memories)
    graph.add_node("assemble_context", nodes.assemble_context)
    graph.add_node("apply_pending_confirmation", nodes.apply_pending_confirmation)
    graph.add_node("classify_request", nodes.classify_request)
    graph.add_node("extract_trip_requirements", nodes.extract_trip_requirements)
    graph.add_node("evaluate_memory_candidates", nodes.evaluate_memory_candidates)
    graph.add_node("request_confirmation", nodes.request_confirmation)
    graph.add_node("generate_response", nodes.generate_response)
    graph.add_node("persist_memory_updates", nodes.persist_memory_updates)
    graph.add_node("summarize_conversation", nodes.summarize_conversation)
    graph.add_node("validate_response", nodes.validate_response)

    graph.add_edge(START, "load_structured_profile")
    graph.add_edge("load_structured_profile", "retrieve_long_term_memories")
    graph.add_edge("retrieve_long_term_memories", "assemble_context")
    graph.add_edge("assemble_context", "apply_pending_confirmation")
    graph.add_conditional_edges(
        "apply_pending_confirmation",
        route_after_confirmation,
        {
            "classify_request": "classify_request",
            "validate_response": "validate_response",
        },
    )
    graph.add_edge("classify_request", "extract_trip_requirements")
    graph.add_edge("extract_trip_requirements", "evaluate_memory_candidates")
    graph.add_edge("evaluate_memory_candidates", "request_confirmation")
    graph.add_edge("request_confirmation", "generate_response")
    graph.add_edge("generate_response", "persist_memory_updates")
    graph.add_conditional_edges(
        "persist_memory_updates",
        route_after_persist,
        {
            "summarize_conversation": "summarize_conversation",
            "validate_response": "validate_response",
        },
    )
    graph.add_edge("summarize_conversation", "validate_response")
    graph.add_edge("validate_response", END)

    return graph.compile(checkpointer=checkpointer)
