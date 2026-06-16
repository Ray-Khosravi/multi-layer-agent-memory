"""Unit tests for the deterministic embedding provider (no infrastructure)."""

import math

import pytest

from llm.embeddings import DeterministicEmbeddingProvider


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


@pytest.fixture
def provider() -> DeterministicEmbeddingProvider:
    return DeterministicEmbeddingProvider(dimension=64)


@pytest.mark.unit
async def test_dimension_matches(provider: DeterministicEmbeddingProvider) -> None:
    vec = await provider.embed("hello world")
    assert len(vec) == 64
    assert provider.dimension == 64


@pytest.mark.unit
async def test_is_deterministic(provider: DeterministicEmbeddingProvider) -> None:
    a = await provider.embed("User prefers aisle seats")
    b = await provider.embed("User prefers aisle seats")
    assert a == b


@pytest.mark.unit
async def test_vectors_are_normalized(provider: DeterministicEmbeddingProvider) -> None:
    vec = await provider.embed("quiet hotel near transit")
    assert math.isclose(math.sqrt(sum(x * x for x in vec)), 1.0, rel_tol=1e-6)


@pytest.mark.unit
async def test_related_text_is_closer_than_unrelated(
    provider: DeterministicEmbeddingProvider,
) -> None:
    query = await provider.embed("aisle seat preference")
    related = await provider.embed("User prefers aisle seats on long flights")
    unrelated = await provider.embed("User is vegetarian and wants meal options")
    assert _cosine(query, related) > _cosine(query, unrelated)


@pytest.mark.unit
async def test_empty_text_does_not_crash(provider: DeterministicEmbeddingProvider) -> None:
    vec = await provider.embed("")
    assert len(vec) == 64


@pytest.mark.unit
def test_zero_dimension_rejected() -> None:
    with pytest.raises(ValueError, match="positive"):
        DeterministicEmbeddingProvider(dimension=0)


@pytest.mark.unit
async def test_batch_matches_single(provider: DeterministicEmbeddingProvider) -> None:
    texts = ["one", "two", "three"]
    batch = await provider.embed_batch(texts)
    singles = [await provider.embed(t) for t in texts]
    assert batch == singles
