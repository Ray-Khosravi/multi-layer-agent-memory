"""
Contract tests for embedding providers (Phase 12).

The deterministic fake and the openai-compatible adapter satisfy the same
EmbeddingProvider contract. The real adapter uses httpx.MockTransport.
"""

import httpx
import pytest

from core.exceptions import EmbeddingDimensionMismatchError, LLMResponseError
from llm.embeddings import DeterministicEmbeddingProvider
from llm.openai_compatible import OpenAICompatibleEmbeddingProvider
from llm.protocols import EmbeddingProvider

pytestmark = pytest.mark.contract


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")


async def test_deterministic_satisfies_contract() -> None:
    provider: EmbeddingProvider = DeterministicEmbeddingProvider(dimension=16)
    vector = await provider.embed("hello")
    assert provider.dimension == 16
    assert len(vector) == 16
    # Deterministic.
    assert await provider.embed("hello") == vector


async def test_openai_embedding_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3, 0.4]}]})

    provider = OpenAICompatibleEmbeddingProvider(
        model="emb",
        api_key="k",
        base_url="http://test",
        dimension=4,
        max_retries=2,
        client=_client(handler),
    )
    vector = await provider.embed("hello")
    assert vector == [0.1, 0.2, 0.3, 0.4]


async def test_openai_embedding_dimension_mismatch_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        # Returns 3 dims, but the provider is configured for 4.
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3]}]})

    provider = OpenAICompatibleEmbeddingProvider(
        model="emb",
        api_key="k",
        base_url="http://test",
        dimension=4,
        max_retries=2,
        client=_client(handler),
    )
    with pytest.raises(EmbeddingDimensionMismatchError):
        await provider.embed("hello")


async def test_openai_embedding_malformed_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": "shape"})

    provider = OpenAICompatibleEmbeddingProvider(
        model="emb",
        api_key="k",
        base_url="http://test",
        dimension=4,
        max_retries=2,
        client=_client(handler),
    )
    with pytest.raises(LLMResponseError):
        await provider.embed("hello")
