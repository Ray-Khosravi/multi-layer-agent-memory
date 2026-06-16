"""
Provider protocols (Instructions section 13, Phase 12).

These structural interfaces let the workflow depend on a CONTRACT, not a
concrete provider. The fake and the openai-compatible adapters both satisfy
them, so swapping providers needs no change to callers — and tests always run on
the fakes.
"""

from typing import Protocol, runtime_checkable

from llm.schemas import ChatMessage, ChatResult


@runtime_checkable
class ChatModel(Protocol):
    """Anything that can turn a system prompt + messages + context into a reply."""

    async def complete(
        self, *, system: str, messages: list[ChatMessage], context: str = ""
    ) -> ChatResult: ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Anything that turns text into a fixed-length vector."""

    @property
    def dimension(self) -> int: ...

    async def embed(self, text: str) -> list[float]: ...

    async def embed_batch(self, texts: list[str]) -> list[list[float]]: ...
