"""
Contract tests for the local fastembed embedding adapter.

A fake fastembed model is injected so the adapter is exercised without
downloading any weights or touching the network. One test uses the real
metadata lookup to confirm the dimension cross-check fails fast on a mismatch.
"""

import pytest

from core.exceptions import EmbeddingDimensionMismatchError
from llm.fastembed_provider import FastEmbedEmbeddingProvider
from llm.protocols import EmbeddingProvider

pytestmark = pytest.mark.contract


class _FakeModel:
    """Stands in for fastembed.TextEmbedding: deterministic 4-dim vectors."""

    def __init__(self, dim: int = 4) -> None:
        self._dim = dim
        self.seen: list[str] = []

    def embed(self, texts: list[str]):
        for text in texts:
            self.seen.append(text)
            base = float(len(text))
            yield [base + i for i in range(self._dim)]


async def test_fastembed_adapter_satisfies_contract() -> None:
    fake = _FakeModel(dim=4)
    provider: EmbeddingProvider = FastEmbedEmbeddingProvider(
        model_name="test-model", dimension=4, query_prefix="query: ", model=fake
    )
    assert provider.dimension == 4

    single = await provider.embed("aisle seat")
    assert len(single) == 4
    assert all(isinstance(x, float) for x in single)

    batch = await provider.embed_batch(["a", "bb"])
    assert [len(v) for v in batch] == [4, 4]
    # The query prefix must be applied to every input text.
    assert all(text.startswith("query: ") for text in fake.seen)


async def test_fastembed_adapter_rejects_dimension_mismatch() -> None:
    fake = _FakeModel(dim=4)
    provider = FastEmbedEmbeddingProvider(
        model_name="test-model", dimension=8, query_prefix="", model=fake
    )
    with pytest.raises(EmbeddingDimensionMismatchError):
        await provider.embed("hello")


def test_fastembed_config_dimension_crosscheck() -> None:
    # Real metadata lookup: e5-large is 1024-dim; a wrong configured value must
    # fail fast at construction, not silently at first embed.
    with pytest.raises(EmbeddingDimensionMismatchError):
        FastEmbedEmbeddingProvider(
            model_name="intfloat/multilingual-e5-large",
            dimension=1536,
            model=_FakeModel(dim=1024),
        )
