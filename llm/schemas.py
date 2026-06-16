"""
Shared LLM data shapes (Phase 12).

Used by both the fake and real chat adapters so callers depend on one stable
contract regardless of provider.
"""

from pydantic import BaseModel, ConfigDict


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatResult(BaseModel):
    """A chat completion plus usage tracking (Instructions section 12)."""

    model_config = ConfigDict(validate_assignment=True)

    content: str
    model: str = "unknown"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
