"""
Contract tests for the native Anthropic chat adapter.

A fake SDK client is injected so the adapter is exercised without network access
or an API key.
"""

import pytest

from core.exceptions import LLMResponseError
from llm.anthropic_provider import AnthropicChatModel
from llm.protocols import ChatModel
from llm.schemas import ChatMessage

pytestmark = pytest.mark.contract


class _Block:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class _Usage:
    input_tokens = 11
    output_tokens = 4


class _Response:
    def __init__(self, blocks: list[_Block]) -> None:
        self.content = blocks
        self.model = "claude-opus-4-8"
        self.usage = _Usage()


class _Messages:
    def __init__(self, blocks: list[_Block]) -> None:
        self._blocks = blocks
        self.last_kwargs: dict | None = None

    async def create(self, **kwargs):
        self.last_kwargs = kwargs
        return _Response(self._blocks)


class _Client:
    def __init__(self, blocks: list[_Block]) -> None:
        self.messages = _Messages(blocks)


async def test_anthropic_adapter_satisfies_contract() -> None:
    client = _Client([_Block("Based on your preferences, I'll prioritize aisle seats.")])
    model: ChatModel = AnthropicChatModel(model="claude-opus-4-8", api_key="x", client=client)
    result = await model.complete(
        system="You are helpful",
        messages=[ChatMessage(role="user", content="Plan a trip")],
        context="CONFIRMED PREFERENCES\n- Preferred seat: aisle",
    )
    assert "aisle" in result.content
    assert result.prompt_tokens == 11
    assert result.completion_tokens == 4
    # temperature must NOT be sent (newer Claude models reject it).
    assert "temperature" not in client.messages.last_kwargs


async def test_anthropic_adapter_empty_content_raises() -> None:
    client = _Client([])
    model = AnthropicChatModel(model="claude-opus-4-8", api_key="x", client=client)
    with pytest.raises(LLMResponseError):
        await model.complete(system="s", messages=[ChatMessage(role="user", content="hi")])
