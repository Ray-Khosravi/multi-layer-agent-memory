"""
Conversation service (Phase 10).

The application-facing entry point for the full memory-aware graph. Like the
Phase 6 short-term service, every operation validates thread ownership before
touching state, so user isolation holds at the conversation boundary. The
difference is the graph here runs all memory nodes.
"""

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph

from memory.short_term.redis_checkpointer import ThreadOwnershipRegistry
from memory.short_term.schemas import ROLE_USER, make_message


def _thread_config(thread_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": thread_id}}


class ConversationService:
    def __init__(self, graph: CompiledStateGraph, ownership: ThreadOwnershipRegistry) -> None:
        self._graph = graph
        self._ownership = ownership

    async def send_message(
        self, *, user_id: str, thread_id: str, request_id: str, content: str
    ) -> dict[str, Any]:
        await self._ownership.claim(user_id=user_id, thread_id=thread_id)
        result = await self._graph.ainvoke(
            {
                "user_id": user_id,
                "thread_id": thread_id,
                "request_id": request_id,
                "messages": [make_message(ROLE_USER, content)],
            },
            _thread_config(thread_id),
        )
        return dict(result)

    async def get_state(self, *, user_id: str, thread_id: str) -> dict[str, Any] | None:
        await self._ownership.validate(user_id=user_id, thread_id=thread_id)
        snapshot = await self._graph.aget_state(_thread_config(thread_id))
        if not snapshot or not snapshot.values:
            return None
        return dict(snapshot.values)

    async def delete_thread(self, *, user_id: str, thread_id: str) -> None:
        await self._ownership.validate(user_id=user_id, thread_id=thread_id, must_exist=True)
        await self._graph.checkpointer.adelete_thread(thread_id)  # type: ignore[union-attr]
        await self._ownership.release(thread_id)
