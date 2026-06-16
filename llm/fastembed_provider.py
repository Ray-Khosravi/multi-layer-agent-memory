"""
Local Hugging Face embedding provider via fastembed (Instructions section 13).

`fastembed` (by Qdrant) runs Hugging Face sentence-embedding models locally
through ONNX Runtime — no `torch`, no API key, no network at inference time.
This is the REAL embedding backend for production: it produces genuine semantic
vectors, unlike the DeterministicEmbeddingProvider (which stays the offline test
default).

Notes:
  * The model weights download once on first use (cached on disk), then run
    fully offline on CPU.
  * The default model is `intfloat/multilingual-e5-large` (1024-dim), a strong
    multilingual retrieval model that covers Persian and English. e5 models
    expect a `query: ` / `passage: ` prefix; because the long-term repository
    embeds both stored memories and queries through the same `embed()` method,
    we apply the single `query_prefix` uniformly — the convention e5 documents
    for symmetric-similarity use.
  * fastembed is synchronous and CPU-bound, so every call is dispatched to a
    worker thread to avoid blocking the event loop.
  * A pre-built model can be injected for testing without any download.
"""

import asyncio
from typing import Any

from core.exceptions import EmbeddingDimensionMismatchError


def _lookup_dimension(model_name: str) -> int | None:
    """Read a model's output dimension from fastembed metadata (no download)."""
    from fastembed import TextEmbedding

    for description in TextEmbedding.list_supported_models():
        if description["model"] == model_name:
            return int(description["dim"])
    return None


class FastEmbedEmbeddingProvider:
    """Real local embeddings backed by a Hugging Face model via fastembed."""

    def __init__(
        self,
        *,
        model_name: str = "intfloat/multilingual-e5-large",
        dimension: int | None = None,
        query_prefix: str = "query: ",
        cache_dir: str | None = None,
        model: Any | None = None,
    ) -> None:
        self._model_name = model_name
        self._query_prefix = query_prefix

        known = _lookup_dimension(model_name)
        if dimension is not None and known is not None and dimension != known:
            raise EmbeddingDimensionMismatchError(
                "EMBEDDING_DIMENSION does not match the model's real output dimension. "
                f"Set EMBEDDING_DIMENSION={known} for this model.",
                details={"model": model_name, "configured": dimension, "model_dim": known},
            )
        resolved = known if known is not None else dimension
        if resolved is None:
            raise EmbeddingDimensionMismatchError(
                "Could not determine embedding dimension for the configured model",
                details={"model": model_name},
            )
        self._dimension = resolved

        if model is not None:
            self._model = model
        else:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed(self, text: str) -> list[float]:
        vectors = await self.embed_batch([text])
        return vectors[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        prepared = [f"{self._query_prefix}{text}" for text in texts]
        vectors = await asyncio.to_thread(self._embed_sync, prepared)
        for vector in vectors:
            if len(vector) != self._dimension:
                raise EmbeddingDimensionMismatchError(
                    "Embedding dimension does not match configuration",
                    details={"got": len(vector), "expected": self._dimension},
                )
        return vectors

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        # fastembed returns a generator of numpy arrays.
        return [[float(x) for x in vector] for vector in self._model.embed(texts)]
