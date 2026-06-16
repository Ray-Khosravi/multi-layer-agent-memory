"""
Native Anthropic (Claude) chat adapter.

Uses the official `anthropic` async SDK against the Messages API (/v1/messages).
Implements the same ChatModel protocol as the fake and openai-compatible
adapters, so the workflow uses it unchanged.

Notes:
  * `temperature` is intentionally NOT sent — newer Claude models (Opus 4.8/4.7,
    Fable 5) reject it with a 400. Steer behavior via the system prompt instead.
  * The SDK auto-retries 429/5xx with exponential backoff (max_retries); the
    remaining provider exceptions are mapped to our domain dependency errors.
  * A client can be injected for testing without network access.
"""

import time
from typing import Any, cast

from anthropic import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncAnthropic,
    RateLimitError,
)

from core.exceptions import (
    DependencyTimeoutError,
    DependencyUnavailableError,
    LLMResponseError,
)
from llm.schemas import ChatMessage, ChatResult


class AnthropicChatModel:
    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        max_tokens: int = 4096,
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
        client: Any | None = None,
    ) -> None:
        self._model = model
        self._max_tokens = max_tokens
        self._client = client or AsyncAnthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries
        )

    async def complete(
        self, *, system: str, messages: list[ChatMessage], context: str = ""
    ) -> ChatResult:
        system_text = f"{system}\n\n{context}".strip() if context else system
        api_messages = [
            {"role": m.role, "content": m.content}
            for m in messages
            if m.role in ("user", "assistant") and m.content.strip()
        ]
        # The Messages API requires a non-empty first user turn.
        if not api_messages or api_messages[0]["role"] != "user":
            api_messages = [{"role": "user", "content": context or "Hello"}, *api_messages]

        started = time.perf_counter()
        try:
            response = await self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=system_text,
                messages=cast("Any", api_messages),
            )
        except APITimeoutError as exc:
            raise DependencyTimeoutError("Anthropic request timed out") from exc
        except (APIConnectionError, RateLimitError) as exc:
            raise DependencyUnavailableError("Anthropic is unavailable") from exc
        except APIStatusError as exc:
            if exc.status_code >= 500:
                raise DependencyUnavailableError("Anthropic server error") from exc
            raise LLMResponseError(
                f"Anthropic request failed ({exc.status_code})"
            ) from exc

        latency_ms = (time.perf_counter() - started) * 1000.0
        text = "".join(
            str(getattr(block, "text", ""))
            for block in response.content
            if getattr(block, "type", None) == "text"
        )
        if not text:
            raise LLMResponseError("Anthropic returned no text content")

        usage = getattr(response, "usage", None)
        return ChatResult(
            content=text,
            model=getattr(response, "model", self._model),
            prompt_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            completion_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            latency_ms=latency_ms,
        )
