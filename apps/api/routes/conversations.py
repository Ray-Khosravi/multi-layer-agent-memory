"""Conversation endpoints (Instructions section 16, Phase 15)."""

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from apps.api.dependencies import Context, CurrentUser, enforce_rate_limit
from apps.api.idempotency import run_idempotent
from core.constants import HEADER_IDEMPOTENCY_KEY, MAX_USER_MESSAGE_CHARS
from core.exceptions import NotFoundError
from core.ids import new_request_id, new_thread_id
from observability.metrics import agent_runs_total, degraded_mode_total

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


class MessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_USER_MESSAGE_CHARS)


def _memory_snapshot(state: dict) -> dict:
    """Project the graph state into the memory-pipeline view the UI renders.

    Every value here is already JSON-safe (nodes call model_dump(mode="json")).
    This is what lets the frontend *show* each layer working on every turn,
    instead of trusting an opaque reply.
    """
    return {
        # Short-term (RedisSaver) — running transcript + rolling summary.
        "short_term": {
            "message_count": len(state.get("messages", [])),
            "summary": state.get("conversation_summary"),
        },
        # Structured (RedisJSON) — confirmed, durable profile facts.
        "structured_profile": state.get("structured_profile"),
        # Long-term (vector search) — what was retrieved for THIS query.
        "long_term": {
            "retrieved": state.get("retrieved_memories", []),
            "degraded": bool(state.get("degraded_mode")),
        },
        # The exact context block handed to the LLM this turn.
        "assembled_context": state.get("assembled_memory_context"),
        # Classification + extracted trip parameters.
        "classification": {
            "intent": state.get("current_intent"),
            "task": state.get("current_task"),
            "origin": state.get("origin"),
            "destination": state.get("destination"),
        },
        # Write pipeline — what the policy decided to do with this turn.
        "decisions": state.get("candidate_memories", []),
        "pending_prompt": state.get("pending_prompt"),
        "workflow_status": state.get("workflow_status"),
    }


@router.post("")
async def create_conversation(context: Context, principal: CurrentUser) -> dict[str, str]:
    """Start a new conversation thread owned by the caller."""
    thread_id = new_thread_id()
    await context.ownership.claim(user_id=principal, thread_id=thread_id)
    return {"thread_id": thread_id}


@router.post("/{thread_id}/messages", dependencies=[Depends(enforce_rate_limit)])
async def post_message(
    thread_id: str,
    body: MessageRequest,
    context: Context,
    principal: CurrentUser,
    idempotency_key: str | None = Header(default=None, alias=HEADER_IDEMPOTENCY_KEY),
) -> dict:
    async def _operation() -> dict:
        state = await context.conversation_service.send_message(
            user_id=principal,
            thread_id=thread_id,
            request_id=new_request_id(),
            content=body.content,
        )
        agent_runs_total.inc()
        if state.get("degraded_mode"):
            degraded_mode_total.inc()
        return {
            "thread_id": thread_id,
            "response": state.get("response_text"),
            "pending_confirmation": bool(state.get("pending_confirmations")),
            "degraded": bool(state.get("degraded_mode")),
            "memory": _memory_snapshot(state),
        }

    return await run_idempotent(
        context, key=idempotency_key, user_id=principal, operation=_operation
    )


@router.get("/{thread_id}")
async def get_conversation(thread_id: str, context: Context, principal: CurrentUser) -> dict:
    state = await context.conversation_service.get_state(user_id=principal, thread_id=thread_id)
    if state is None:
        raise NotFoundError("Conversation not found", details={"thread_id": thread_id})
    return {
        "thread_id": thread_id,
        "messages": state.get("messages", []),
        "workflow_status": state.get("workflow_status"),
    }


@router.delete("/{thread_id}")
async def delete_conversation(
    thread_id: str, context: Context, principal: CurrentUser
) -> dict[str, str]:
    await context.conversation_service.delete_thread(user_id=principal, thread_id=thread_id)
    return {"status": "deleted", "thread_id": thread_id}
