"""
Hybrid reranking for retrieved memories (Instructions section 7.2, Phase 9).

Pure vector similarity is not enough. A memory that is slightly less similar but
much more recent or important can be more useful. The combined score is:

    score = w_sim * similarity
          + w_importance * importance
          + w_recency * recency_factor

recency_factor decays with age (half every `half_life_days`). All inputs are in
[0, 1], so the score is too. This module is pure and infrastructure-free.
"""

from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from core.clock import utc_now
from memory.long_term.schema import LongTermMemory


@dataclass(frozen=True)
class RerankWeights:
    """Relative weights for the combined score. Need not sum to 1."""

    similarity: float = 0.6
    importance: float = 0.2
    recency: float = 0.2


class ScoredMemory(BaseModel):
    """A memory paired with its similarity and final combined score."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    memory: LongTermMemory
    similarity: float
    score: float


def recency_factor(created_at: datetime, *, now: datetime, half_life_days: float) -> float:
    """Return a 0..1 recency weight that halves every `half_life_days`."""
    age_days = max(0.0, (now - created_at).total_seconds() / 86400.0)
    return float(0.5 ** (age_days / half_life_days))


def combined_score(
    *,
    similarity: float,
    importance: float,
    created_at: datetime,
    now: datetime,
    weights: RerankWeights,
    half_life_days: float,
) -> float:
    recency = recency_factor(created_at, now=now, half_life_days=half_life_days)
    return (
        weights.similarity * similarity
        + weights.importance * importance
        + weights.recency * recency
    )


def rerank(
    scored: list[tuple[LongTermMemory, float]],
    *,
    weights: RerankWeights | None = None,
    now: datetime | None = None,
    half_life_days: float = 30.0,
) -> list[ScoredMemory]:
    """Combine similarity with importance and recency, returning a sorted list
    (highest combined score first)."""
    weights = weights or RerankWeights()
    now = now or utc_now()
    result = [
        ScoredMemory(
            memory=memory,
            similarity=similarity,
            score=combined_score(
                similarity=similarity,
                importance=memory.importance,
                created_at=memory.created_at,
                now=now,
                weights=weights,
                half_life_days=half_life_days,
            ),
        )
        for memory, similarity in scored
    ]
    result.sort(key=lambda sm: sm.score, reverse=True)
    return result
