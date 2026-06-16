"""Unit tests for hybrid reranking (Phase 9). Pure, no infrastructure."""

from datetime import UTC, datetime, timedelta

import pytest

from memory.long_term.reranking import (
    RerankWeights,
    recency_factor,
    rerank,
)
from memory.long_term.schema import LongTermMemory, MemoryType

NOW = datetime(2026, 6, 1, tzinfo=UTC)


def _mem(content: str, *, importance: float = 0.5, age_days: int = 0) -> LongTermMemory:
    return LongTermMemory(
        user_id="A",
        content=content,
        memory_type=MemoryType.PREFERENCE,
        importance=importance,
        created_at=NOW - timedelta(days=age_days),
    )


@pytest.mark.unit
def test_recency_factor_decays_by_half_life() -> None:
    fresh = recency_factor(NOW, now=NOW, half_life_days=30)
    half = recency_factor(NOW - timedelta(days=30), now=NOW, half_life_days=30)
    assert fresh == pytest.approx(1.0)
    assert half == pytest.approx(0.5)


@pytest.mark.unit
def test_higher_similarity_ranks_first() -> None:
    a = _mem("a")
    b = _mem("b")
    ranked = rerank([(a, 0.6), (b, 0.9)], now=NOW)
    assert ranked[0].memory.content == "b"


@pytest.mark.unit
def test_importance_breaks_ties() -> None:
    low = _mem("low", importance=0.1)
    high = _mem("high", importance=0.9)
    ranked = rerank([(low, 0.8), (high, 0.8)], now=NOW)
    assert ranked[0].memory.content == "high"


@pytest.mark.unit
def test_recency_breaks_ties() -> None:
    old = _mem("old", age_days=120)
    recent = _mem("recent", age_days=0)
    weights = RerankWeights(similarity=0.5, importance=0.0, recency=0.5)
    ranked = rerank([(old, 0.8), (recent, 0.8)], weights=weights, now=NOW)
    assert ranked[0].memory.content == "recent"


@pytest.mark.unit
def test_scores_are_sorted_descending() -> None:
    mems = [(_mem(str(i)), 0.1 * i) for i in range(5)]
    ranked = rerank(mems, now=NOW)
    scores = [sm.score for sm in ranked]
    assert scores == sorted(scores, reverse=True)
