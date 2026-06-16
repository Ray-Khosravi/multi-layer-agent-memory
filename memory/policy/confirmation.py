"""
Confirmation rules (Instructions sections 7.3 and 8, Phase 3).

Two reasons a structured-profile write needs explicit user confirmation:

  1. The field is sensitive (loyalty number, email, ...) — listed in
     SENSITIVE_PROFILE_FIELDS. These must never be written from inferred output.

  2. The information is a soft habit statement ("I always prefer aisle"), which
     should be confirmed before being promoted from inferred long-term memory to
     the confirmed structured profile. An explicit directive ("from now on")
     does not need confirmation.

Confirmation is requested by the policy engine; this module decides whether it
is required AND drives the multi-turn confirmation workflow (Phase 13): build a
prompt, hold a pending confirmation across turns, interpret the user's reply
(confirm / reject / change / unclear), and write to the structured profile ONLY
after an explicit confirmation.
"""

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from core.clock import SYSTEM_CLOCK, Clock, utc_now
from core.constants import SENSITIVE_PROFILE_FIELDS
from memory.policy.schemas import MemoryDecision
from memory.structured.repository import StructuredProfileRepository


def _top_level_field(structured_path: str) -> str:
    """Return the first segment of a dotted path, e.g.
    'loyalty_programs.air_canada' → 'loyalty_programs'."""
    return structured_path.split(".", 1)[0]


def is_sensitive_path(structured_path: str | None) -> bool:
    """True if the structured path targets a sensitive field."""
    if not structured_path:
        return False
    return _top_level_field(structured_path) in SENSITIVE_PROFILE_FIELDS


def requires_confirmation(
    *,
    structured_path: str | None,
    is_directive: bool,
    is_correction: bool,
) -> bool:
    """Decide whether promoting this information to the structured profile
    requires explicit confirmation.

    Sensitive fields always require it. Otherwise, a non-directive,
    non-correction (i.e. a soft habit statement) requires it so that inferred
    preferences are never silently confirmed.
    """
    if is_sensitive_path(structured_path):
        return True
    # An explicit directive or correction is treated as confirmed intent.
    return not (is_directive or is_correction)


# ---------------------------------------------------------------------------
# Multi-turn confirmation workflow (Phase 13)
# ---------------------------------------------------------------------------
_LOYALTY_ID_RE = re.compile(r"\b([A-Z]{2}-?\d{4,})\b")
_CONFIRM_RE = re.compile(
    r"\b(yes|yeah|yep|yup|sure|ok|okay|confirm|save it|please do|go ahead|do it)\b",
    re.IGNORECASE,
)
_REJECT_RE = re.compile(
    r"\b(no|nope|don'?t|do not|cancel|reject|never ?mind|forget it)\b", re.IGNORECASE
)
_CHANGE_RE = re.compile(r"\b(actually|instead|change it|rather|correction)\b", re.IGNORECASE)


class ConfirmationOutcome(StrEnum):
    CONFIRM = "confirm"
    REJECT = "reject"
    CHANGED = "changed"
    UNCLEAR = "unclear"


class PendingConfirmation(BaseModel):
    """A confirmation awaiting the user's reply, carried in short-term state."""

    model_config = ConfigDict(validate_assignment=True)

    confirmation_id: str = Field(default_factory=lambda: f"cfm_{uuid.uuid4().hex}")
    user_id: str
    thread_id: str | None = None
    structured_path: str
    structured_value: Any
    content: str
    prompt: str
    created_at: datetime = Field(default_factory=utc_now)


class ConfirmationService:
    """Builds prompts, holds pending confirmations, and applies confirmed facts."""

    def __init__(self, *, clock: Clock = SYSTEM_CLOCK, ttl_seconds: int = 3600) -> None:
        self._clock = clock
        self._ttl_seconds = ttl_seconds

    def build_prompt(self, decision: MemoryDecision) -> str:
        candidate = decision.candidate
        if candidate is None:
            return "Would you like me to save this to your profile?"
        path = candidate.structured_path or ""
        if path.startswith("loyalty_programs."):
            return (
                f"Would you like me to save your loyalty number "
                f"{candidate.structured_value} for future trips?"
            )
        return f"Would you like me to save this to your profile: {candidate.content}?"

    def create_pending(
        self, *, user_id: str, thread_id: str | None, decision: MemoryDecision
    ) -> PendingConfirmation:
        candidate = decision.candidate
        assert candidate is not None and candidate.structured_path is not None
        path = candidate.structured_path
        raw = candidate.structured_value
        if path.startswith("loyalty_programs."):
            value: Any = {"member_id": raw, "verified": True}
            content = f"loyalty number {raw}"
        else:
            value = raw
            content = f"{path} = {raw}"
        return PendingConfirmation(
            user_id=user_id,
            thread_id=thread_id,
            structured_path=path,
            structured_value=value,
            content=content,
            prompt=self.build_prompt(decision),
            created_at=self._clock.now(),
        )

    def _current_value(self, pending: PendingConfirmation) -> str | None:
        if isinstance(pending.structured_value, dict):
            member = pending.structured_value.get("member_id")
            return str(member) if member is not None else None
        return str(pending.structured_value) if pending.structured_value is not None else None

    def interpret_reply(
        self, text: str, *, pending: PendingConfirmation | None = None
    ) -> ConfirmationOutcome:
        """Classify the user's reply to a pending confirmation."""
        # A new, different value means the user is changing it before confirming.
        new_ids = _LOYALTY_ID_RE.findall(text)
        if pending is not None and new_ids:
            current = self._current_value(pending)
            if any(found != current for found in new_ids):
                return ConfirmationOutcome.CHANGED
        if _REJECT_RE.search(text):
            return ConfirmationOutcome.REJECT
        if _CONFIRM_RE.search(text):
            return ConfirmationOutcome.CONFIRM
        if _CHANGE_RE.search(text):
            return ConfirmationOutcome.CHANGED
        return ConfirmationOutcome.UNCLEAR

    def repending_from_reply(self, text: str, pending: PendingConfirmation) -> PendingConfirmation:
        """Build a new pending confirmation for a changed value."""
        new_ids = _LOYALTY_ID_RE.findall(text)
        new_raw = new_ids[0] if new_ids else self._current_value(pending)
        if pending.structured_path.startswith("loyalty_programs."):
            value: Any = {"member_id": new_raw, "verified": True}
            content = f"loyalty number {new_raw}"
            prompt = f"Got it. Would you like me to save loyalty number {new_raw} instead?"
        else:
            value = new_raw
            content = f"{pending.structured_path} = {new_raw}"
            prompt = f"Got it. Save {content} to your profile?"
        return PendingConfirmation(
            user_id=pending.user_id,
            thread_id=pending.thread_id,
            structured_path=pending.structured_path,
            structured_value=value,
            content=content,
            prompt=prompt,
            created_at=self._clock.now(),
        )

    def is_abandoned(self, pending: PendingConfirmation) -> bool:
        age = (self._clock.now() - pending.created_at).total_seconds()
        return age > self._ttl_seconds

    async def apply(
        self,
        pending: PendingConfirmation,
        profile_repo: StructuredProfileRepository,
        *,
        user_id: str,
    ) -> None:
        """Write the confirmed value to the structured profile."""
        profile = await profile_repo.get_or_create(user_id)
        await profile_repo.patch(
            user_id,
            updates={pending.structured_path: pending.structured_value},
            expected_version=profile.version,
            reason=f"User confirmed {pending.content}",
        )
