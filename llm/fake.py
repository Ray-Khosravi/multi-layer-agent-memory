"""
Deterministic fake chat model (Instructions section 25.7, Phase 10).

Clearly named FakeChatModel — it performs NO real inference. It produces a
predictable reply derived from the assembled context, so the whole workflow and
its tests run offline. The real provider (Phase 12) implements the same
`complete` shape.

The fake's behavior: if the context contains preference bullets (structured or
long-term), it answers by listing which preferences it will apply. This is
exactly what the cross-session personalization scenario needs to verify.
"""

import re

from llm.schemas import ChatMessage, ChatResult

__all__ = ["ChatMessage", "ChatResult", "FakeChatModel"]

_BULLET_LABEL_RE = re.compile(r"^\[[^\]]*\]\s*")


def _preference_lines(context: str) -> list[str]:
    """Pull the bullet items out of the assembled context, dropping any
    `[type, confidence=...]` label so the reply reads naturally."""
    lines: list[str] = []
    for raw in context.splitlines():
        stripped = raw.strip()
        if stripped.startswith("- "):
            item = _BULLET_LABEL_RE.sub("", stripped[2:].strip())
            lines.append(item)
    return lines


class FakeChatModel:
    """Deterministic stand-in for a chat LLM."""

    def __init__(self, *, model: str = "fake-model") -> None:
        self._model = model

    async def complete(
        self, *, system: str, messages: list[ChatMessage], context: str = ""
    ) -> ChatResult:
        preferences = _preference_lines(context)
        if preferences:
            body = "Based on your saved preferences, I will prioritize:\n" + "\n".join(
                f"- {pref}" for pref in preferences
            )
        else:
            body = "I can help you plan your trip. Could you share your travel preferences?"
        return ChatResult(
            content=body,
            model=self._model,
            prompt_tokens=max(0, len(context) // 4),
            completion_tokens=max(0, len(body) // 4),
        )
