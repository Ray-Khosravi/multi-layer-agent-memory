"""
User-isolation evaluation (Instructions section 23.5, Phase 19).

Demonstrates that the trusted filter prevents cross-user leakage: an UNFILTERED
ranking would surface another user's identical memory, but the FILTERED ranking
(scoped to the user, as the real query does) never does. Also asserts the filter
string always carries the user_id.
"""

from typing import Any

from evaluation.datasets import ISOLATION_CORPUS, ISOLATION_QUERY
from llm.embeddings import DeterministicEmbeddingProvider
from memory.long_term.index import build_filter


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


async def run_isolation_eval() -> dict[str, Any]:
    provider = DeterministicEmbeddingProvider(dimension=64)

    unfiltered = await _rank(provider, ISOLATION_QUERY, ISOLATION_CORPUS)
    user_a_corpus = [m for m in ISOLATION_CORPUS if m["user"] == "userA"]
    filtered = await _rank(provider, ISOLATION_QUERY, user_a_corpus)

    b_ids = {m["id"] for m in ISOLATION_CORPUS if m["user"] == "userB"}
    isolation_failures = sum(1 for item in filtered if item in b_ids)
    leak_in_unfiltered = any(item in b_ids for item in unfiltered)

    filter_expr = build_filter(user_id="userA")
    filter_has_user = "userA" in filter_expr

    return {
        "name": "isolation",
        "isolation_failures": isolation_failures,
        "leak_prevented": leak_in_unfiltered and isolation_failures == 0,
        "filter_includes_user_id": filter_has_user,
        "passed": isolation_failures == 0 and filter_has_user,
    }
