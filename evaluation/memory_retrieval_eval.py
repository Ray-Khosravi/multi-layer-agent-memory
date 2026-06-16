"""
Retrieval quality evaluation (Instructions section 23.1, Phase 19).

Ranks the corpus per query using the deterministic embedding provider (cosine
similarity), then reports Recall@k, Precision@k, and MRR. No Redis needed — the
ranking is computed directly so the report is fully reproducible.
"""

from typing import Any, cast

from evaluation.datasets import RETRIEVAL_CORPUS, RETRIEVAL_QUERIES
from evaluation.metrics import mean, precision_at_k, recall_at_k, reciprocal_rank
from llm.embeddings import DeterministicEmbeddingProvider

RECALL_AT_K_THRESHOLD = 0.9


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


async def _rank(
    provider: DeterministicEmbeddingProvider, query: str, corpus: list[dict[str, str]]
) -> list[str]:
    query_vec = await provider.embed(query)
    scored = [
        (item["id"], _cosine(query_vec, await provider.embed(item["content"]))) for item in corpus
    ]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return [item_id for item_id, _ in scored]


async def run_retrieval_eval(*, k: int = 3) -> dict[str, Any]:
    provider = DeterministicEmbeddingProvider(dimension=64)
    recalls: list[float] = []
    precisions: list[float] = []
    rrs: list[float] = []
    per_query: list[dict[str, Any]] = []

    for case in RETRIEVAL_QUERIES:
        query = str(case["query"])
        relevant = cast("list[str]", case["relevant"])
        ranked = await _rank(provider, query, RETRIEVAL_CORPUS)
        r = recall_at_k(ranked, relevant, k)
        p = precision_at_k(ranked, relevant, k)
        rr = reciprocal_rank(ranked, relevant)
        recalls.append(r)
        precisions.append(p)
        rrs.append(rr)
        per_query.append({"query": query, "recall_at_k": r, "mrr": rr})

    recall = mean(recalls)
    return {
        "name": "retrieval",
        "k": k,
        "recall_at_k": recall,
        "precision_at_k": mean(precisions),
        "mrr": mean(rrs),
        "passed": recall >= RECALL_AT_K_THRESHOLD,
        "per_query": per_query,
    }
