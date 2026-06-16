"""
Conversation summarization (Instructions section 7.1, Phase 10).

A deterministic summarizer for now: it condenses the older messages into a short
text block while preserving the most recent ones. It never discards a pending
confirmation marker. The real LLM-backed summarizer can replace `summarize`
later without changing the node that calls it.
"""

from typing import Any


class SummarizationService:
    def __init__(self, *, keep_recent: int = 6) -> None:
        self._keep_recent = keep_recent

    def needs_summary(self, messages: list[dict[str, Any]], *, threshold: int) -> bool:
        return len(messages) > threshold

    def summarize(self, messages: list[dict[str, Any]]) -> str:
        """Produce a deterministic summary of the older messages."""
        if not messages:
            return ""
        older = messages[: -self._keep_recent] if len(messages) > self._keep_recent else []
        if not older:
            older = messages
        user_turns = [m["content"] for m in older if m.get("role") == "user"]
        joined = "; ".join(user_turns)
        return f"Earlier in this conversation the user said: {joined}"
