"""
Embedding providers (Instructions sections 13 and Phase 7).

The protocol is async so a real HTTP-backed provider (Phase 12) can implement it
without changing callers. The DeterministicEmbeddingProvider produces stable,
offline vectors so the entire test suite runs without any paid API.

Determinism with meaning: the fake provider uses a *signed hashing vectorizer*
over both whole words and character trigrams. Each feature contributes +/-1 to
one dimension chosen by its hash. Including trigrams gives sub-word overlap, so
"seat" and "seats" (or "prefer" and "preference") point in similar directions —
making retrieval behave like a real embedding model. Two texts sharing words or
word-stems get positive cosine similarity; the same text always yields the same
vector.
"""

import hashlib
import math
import re

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class DeterministicEmbeddingProvider:
    """Stable, offline fake embeddings. For tests and local development only."""

    def __init__(self, dimension: int = 1536) -> None:
        if dimension <= 0:
            raise ValueError("Embedding dimension must be positive")
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed(self, text: str) -> list[float]:
        return self._vector(text)

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def _features(self, text: str) -> list[str]:
        """Whole words plus padded character trigrams for sub-word overlap."""
        tokens = _TOKEN_RE.findall(text.lower()) or ["empty"]
        features: list[str] = []
        for token in tokens:
            features.append(token)
            padded = f"#{token}#"
            features.extend(padded[i : i + 3] for i in range(len(padded) - 2))
        return features

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for feature in self._features(text):
            digest = hashlib.sha256(feature.encode("utf-8")).digest()
            value = int.from_bytes(digest[:8], "big")
            index = value % self._dimension
            sign = 1.0 if (value >> 63) & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(component * component for component in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [component / norm for component in vector]
