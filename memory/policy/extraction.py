"""
Rule-based signal extraction (Instructions section 26, Phase 3).

This module reads a raw user message and detects deterministic signals WITHOUT
any LLM. The decision engine consumes these signals. Keeping extraction separate
means we can later add an LLM-assisted extractor (Phase 13) behind the same
ExtractedSignals shape without touching the engine.

Everything here is pure functions over strings — fully testable offline.
"""

import re

from pydantic import BaseModel, ConfigDict, Field

from memory.structured.schemas import SeatPreference

# --- Pattern groups --------------------------------------------------------
# "for this trip only", "just this once" → a constraint scoped to the session.
_TEMPORARY_PATTERNS = (
    r"for this trip only",
    r"this trip only",
    r"just this (?:time|once|trip)",
    r"only this (?:time|trip)",
    r"for today only",
    r"for this flight only",
)

# "from now on" is the strongest directive — an explicit instruction to change
# the durable profile. Tracked separately from softer habit words.
_DIRECTIVE_PATTERNS = (r"from now on",)

# Habit statements: persistent but softer; promoting these to the profile
# should ask for confirmation first (inferred vs confirmed).
_PERSISTENT_PATTERNS = (
    r"from now on",
    r"\balways\b",
    r"\busually\b",
    r"\bgenerally\b",
    r"\bnormally\b",
    r"i tend to",
    r"i prefer",
)

# Explicit corrections of an earlier preference.
_CORRECTION_PATTERNS = (
    r"no longer",
    r"not anymore",
    r"instead of",
    r"changed my mind",
    r"i now prefer",
    r"now i prefer",
    r"do(?:n'?t| not) prefer",
    r"stop preferring",
)

# Explicit deletion requests.
_DELETION_PATTERNS = (
    r"\bforget\b",
    r"\bdelete\b",
    r"\bremove\b",
    r"\berase\b",
    r"do(?:n'?t| not) remember",
)

# Temporary date/time constraints that belong only to the current conversation.
_TEMPORAL_CONSTRAINT_PATTERNS = (
    r"\btomorrow\b",
    r"\btoday\b",
    r"\btonight\b",
    r"\bnext (?:week|month)\b",
    r"\bthis (?:morning|afternoon|evening|weekend)\b",
)

# A loyalty / membership identifier, e.g. "AC-123456" or "AC123456".
# Matched on the ORIGINAL message to preserve case.
_LOYALTY_ID_PATTERN = re.compile(r"\b([A-Z]{2}-?\d{4,})\b")

# A seat preference keyword.
_SEAT_PATTERN = re.compile(r"\b(aisle|window|middle)\b")

# Known airline names mapped to loyalty-program keys.
_KNOWN_AIRLINES = {
    "air canada": "air_canada",
    "united": "united",
    "delta": "delta",
    "lufthansa": "lufthansa",
}


class ExtractedSignals(BaseModel):
    """Deterministic flags and values pulled from one user message."""

    model_config = ConfigDict(validate_assignment=True)

    is_temporary: bool = False
    is_directive: bool = False
    is_persistent: bool = False
    is_correction: bool = False
    is_deletion: bool = False
    has_temporal_constraint: bool = False
    mentions_loyalty: bool = False
    loyalty_ids: list[str] = Field(default_factory=list)
    loyalty_program: str | None = None
    seat_preference: SeatPreference | None = None


def _matches_any(patterns: tuple[str, ...], text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def _detect_program(text: str) -> str | None:
    for name, key in _KNOWN_AIRLINES.items():
        if name in text:
            return key
    return None


def extract_signals(message: str) -> ExtractedSignals:
    """Parse a user message into a typed set of deterministic signals."""
    text = message.lower()

    loyalty_ids = [m.group(1) for m in _LOYALTY_ID_PATTERN.finditer(message)]
    mentions_loyalty = any(
        kw in text for kw in ("loyalty", "member", "frequent flyer", "frequent-flyer")
    )

    seat_match = _SEAT_PATTERN.search(text)
    seat = SeatPreference(seat_match.group(1)) if seat_match else None

    return ExtractedSignals(
        is_temporary=_matches_any(_TEMPORARY_PATTERNS, text),
        is_directive=_matches_any(_DIRECTIVE_PATTERNS, text),
        is_persistent=_matches_any(_PERSISTENT_PATTERNS, text),
        is_correction=_matches_any(_CORRECTION_PATTERNS, text),
        is_deletion=_matches_any(_DELETION_PATTERNS, text),
        has_temporal_constraint=_matches_any(_TEMPORAL_CONSTRAINT_PATTERNS, text),
        mentions_loyalty=mentions_loyalty or bool(loyalty_ids),
        loyalty_ids=loyalty_ids,
        loyalty_program=_detect_program(text),
        seat_preference=seat,
    )


def extract_preference_dimension(content: str) -> tuple[str, str] | None:
    """Return a (dimension, value) pair for a recognizable preference.

    Used by contradiction detection: two memories conflict when they share a
    dimension but differ in value (e.g. seat_preference aisle vs window).
    The prototype recognizes the seat dimension; more can be added later.
    """
    seat_match = _SEAT_PATTERN.search(content.lower())
    if seat_match:
        return ("seat_preference", seat_match.group(1))
    return None
