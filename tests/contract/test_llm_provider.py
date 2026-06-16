"""
Contract tests for chat model providers (Phase 12).

The fake and the openai-compatible adapter must satisfy the same ChatModel
contract. The real adapter is exercised with httpx.MockTransport, so no network
or paid API is involved.
"""

import httpx
import pytest

from core.exceptions import (
    DependencyTimeoutError,
    DependencyUnavailableError,
    LLMResponseError,
)
from llm.fake import FakeChatModel
from llm.openai_compatible import OpenAICompatibleChatModel
from llm.protocols import ChatModel
from llm.schemas import ChatMessage

pytestmark = pytest.mark.contract


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")


def _chat(transport_client: httpx.AsyncClient) -> OpenAICompatibleChatModel:
    return OpenAICompatibleChatModel(
        model="gpt-test",
        api_key="k",
        base_url="http://test",
        max_retries=2,
        client=transport_client,
    )


async def test_fake_satisfies_contract() -> None:
    model: ChatModel = FakeChatModel()
    result = await model.complete(system="s", messages=[ChatMessage(role="user", content="hi")])
    assert isinstance(result.content, str)
    assert result.content


async def test_openai_success_parses_and_tracks_tokens() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "gpt-test",
                "choices": [{"message": {"role": "assistant", "content": "Hello!"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 3},
            },
        )

    model = _chat(_client(handler))
    result = await model.complete(
        system="You are helpful",
        messages=[ChatMessage(role="user", content="hi")],
        context="CONTEXT",
    )
    assert result.content == "Hello!"
    assert result.prompt_tokens == 11
    assert result.completion_tokens == 3


async def test_openai_malformed_response_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": "shape"})

    model = _chat(_client(handler))
    with pytest.raises(LLMResponseError):
        await model.complete(system="s", messages=[ChatMessage(role="user", content="hi")])


async def test_openai_timeout_raises_dependency_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out")

    model = _chat(_client(handler))
    with pytest.raises(DependencyTimeoutError):
        await model.complete(system="s", messages=[ChatMessage(role="user", content="hi")])


async def test_openai_server_error_raises_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    model = _chat(_client(handler))
    with pytest.raises(DependencyUnavailableError):
        await model.complete(system="s", messages=[ChatMessage(role="user", content="hi")])
