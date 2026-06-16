"""
Personalization evaluation (Instructions section 23.4, Phase 19).

Compares the assembled context WITHOUT memory vs WITH long-term memory and
measures how many expected preference tokens appear. With memory must cover
more tokens than the empty baseline.
"""

from typing import Any

from agent.services.context_assembler import ContextAssembler
from evaluation.datasets import (
    PERSONALIZATION_EXPECTED_TOKENS,
    PERSONALIZATION_MEMORIES,
)
from llm.embeddings import DeterministicEmbeddingProvider
from memory.long_term.reranking import ScoredMemory
from memory.long_term.schema import LongTermMemory, MemoryType


async def run_personalization_eval() -> dict[str, Any]:
    assembler = ContextAssembler(max_tokens=2000, max_memories=10)
    provider = DeterministicEmbeddingProvider(dimension=64)

    scored: list[ScoredMemory] = []
    for content in PERSONALIZATION_MEMORIES:
        await provider.embed(content)  # exercise the provider path
        memory = LongTermMemory(user_id="u", content=content, memory_type=MemoryType.PREFERENCE)
        scored.append(ScoredMemory(memory=memory, similarity=0.9, score=0.9))

    baseline = assembler.assemble(profile=None, memories=[]).text.lower()
    with_memory = assembler.assemble(profile=None, memories=scored).text.lower()

    def _coverage(text: str) -> float:
        hits = sum(1 for token in PERSONALIZATION_EXPECTED_TOKENS if token in text)
        return hits / len(PERSONALIZATION_EXPECTED_TOKENS)

    baseline_cov = _coverage(baseline)
    memory_cov = _coverage(with_memory)
    return {
        "name": "personalization",
        "baseline_coverage": baseline_cov,
        "with_memory_coverage": memory_cov,
        "improvement": memory_cov - baseline_cov,
        "passed": memory_cov > baseline_cov,
    }
