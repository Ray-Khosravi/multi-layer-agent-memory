"""
OpenAI-compatible chat and embedding adapters (Instructions section 13, Phase 12).

Real HTTP providers built on httpx. Each call has a timeout, retries transient
failures (network errors, 429, 5xx) with exponential backoff + jitter, validates
the response shape with explicit parsing, and tracks tokens and latency.

The model NEVER writes to Redis or chooses a filter — it only returns text. A
client can be injected for testing (httpx.MockTransport), so these adapters are
fully testable without a real provider.
"""

import time
from typing import Any

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from core.exceptions import (
    DependencyTimeoutError,
    DependencyUnavailableError,
    EmbeddingDimensionMismatchError,
    LLMResponseError,
)
from llm.schemas import ChatMessage, ChatResult


class _RetryableStatusError(Exception):
    """Raised internally for a 429/5xx response so tenacity retries it."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"retryable status {status_code}")
        self.status_code = status_code


_RETRYABLE = (httpx.TimeoutException, httpx.TransportError, _RetryableStatusError)


async def _post_with_retry(
    client: httpx.AsyncClient, path: str, payload: dict[str, Any], *, max_retries: int
) -> httpx.Response:
    """POST with bounded retries on transient failures. Maps the final failure
    to a domain dependency error."""
    try:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(max(1, max_retries)),
            wait=wait_exponential_jitter(initial=0.02, max=0.5),
            retry=retry_if_exception_type(_RETRYABLE),
            reraise=True,
        ):
            with attempt:
                response = await client.post(path, json=payload)
                if response.status_code == 429 or response.status_code >= 500:
                    raise _RetryableStatusError(response.status_code)
                return response
    except httpx.TimeoutException as exc:
        raise DependencyTimeoutError("LLM provider timed out") from exc
    except (httpx.TransportError, _RetryableStatusError) as exc:
        raise DependencyUnavailableError("LLM provider is unavailable") from exc
    raise DependencyUnavailableError("LLM provider returned no response")


class OpenAICompatibleChatModel:
    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        temperature: float = 0.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._model = model
        self._temperature = temperature
        self._max_retries = max_retries
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def complete(
        self, *, system: str, messages: list[ChatMessage], context: str = ""
    ) -> ChatResult:
        system_content = f"{system}\n\n{context}".strip() if context else system
        payload = {
            "model": self._model,
            "temperature": self._temperature,
            "messages": [
                {"role": "system", "content": system_content},
                *[{"role": m.role, "content": m.content} for m in messages],
            ],
        }
        started = time.perf_counter()
        response = await _post_with_retry(
            self._client, "/chat/completions", payload, max_retries=self._max_retries
        )
        latency_ms = (time.perf_counter() - started) * 1000.0
        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMResponseError("Malformed chat completion response") from exc
        usage = data.get("usage") or {}
        return ChatResult(
            content=content,
            model=data.get("model", self._model),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            latency_ms=latency_ms,
        )


class OpenAICompatibleEmbeddingProvider:
    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str,
        dimension: int,
        timeout_seconds: float = 10.0,
        max_retries: int = 3,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._model = model
        self._dimension = dimension
        self._max_retries = max_retries
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed(self, text: str) -> list[float]:
        vectors = await self.embed_batch([text])
        return vectors[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        payload = {"model": self._model, "input": texts}
        response = await _post_with_retry(
            self._client, "/embeddings", payload, max_retries=self._max_retries
        )
        data = response.json()
        try:
            vectors = [item["embedding"] for item in data["data"]]
        except (KeyError, TypeError) as exc:
            raise LLMResponseError("Malformed embedding response") from exc
        for vector in vectors:
            if len(vector) != self._dimension:
                raise EmbeddingDimensionMismatchError(
                    "Embedding dimension does not match configuration",
                    details={"got": len(vector), "expected": self._dimension},
                )
        return [[float(x) for x in vector] for vector in vectors]
