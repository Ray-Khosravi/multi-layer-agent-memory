"""
Retrieval metrics (Instructions section 23.1, Phase 19).

Pure functions over ranked id lists and a relevant set. Deterministic, so
evaluation reports are reproducible.
"""

from collections.abc import Iterable, Sequence


def precision_at_k(ranked_ids: Sequence[str], relevant: Iterable[str], k: int) -> float:
    if k <= 0:
        return 0.0
    relevant_set = set(relevant)
    top_k = ranked_ids[:k]
    hits = sum(1 for item in top_k if item in relevant_set)
    return hits / k


def recall_at_k(ranked_ids: Sequence[str], relevant: Iterable[str], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set:
        return 1.0
    top_k = ranked_ids[:k]
    hits = sum(1 for item in top_k if item in relevant_set)
    return hits / len(relevant_set)


def reciprocal_rank(ranked_ids: Sequence[str], relevant: Iterable[str]) -> float:
    relevant_set = set(relevant)
    for index, item in enumerate(ranked_ids, start=1):
        if item in relevant_set:
            return 1.0 / index
    return 0.0


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0
