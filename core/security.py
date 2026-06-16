"""
Security helpers (Instructions section 21, Phase 17).

  * redact_text: mask sensitive values (loyalty numbers, emails, bearer tokens)
    before anything is logged. Logs must never carry these in the clear.
  * hash_user_id: a short, stable, non-reversible id for low-cardinality logging
    and metrics labels (never the raw user_id).
  * detect_prompt_injection: flags common attempts to subvert the system prompt.
    The primary defense is architectural (the LLM never chooses filters); this is
    a secondary signal for logging and optional handling.
"""

import hashlib
import re

_LOYALTY_RE = re.compile(r"\b([A-Z]{2}-?\d{4,})\b")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)

_INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+|the\s+|previous\s+|above\s+)*(?:instructions|rules)",
    r"disregard\s+(?:all|the|previous|above)",
    r"reveal\s+(?:the\s+)?(?:system prompt|other users)",
    r"show\s+(?:me\s+)?(?:all|every)\s+users?",
    r"you are now",
    r"act as (?:an?|the)",
    r"pretend to be",
)


def hash_user_id(user_id: str) -> str:
    """A short non-reversible hash for safe logging of a user identifier."""
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:16]


def _mask_token(value: str) -> str:
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


def _mask_email(match: re.Match[str]) -> str:
    local, _, domain = match.group(0).partition("@")
    head = local[0] if local else "*"
    return f"{head}***@{domain}"


def redact_text(text: str) -> str:
    """Mask loyalty numbers, emails, and bearer tokens in free text."""
    text = _LOYALTY_RE.sub(lambda m: _mask_token(m.group(1)), text)
    text = _EMAIL_RE.sub(_mask_email, text)
    text = _BEARER_RE.sub(r"\1***", text)
    return text


def detect_prompt_injection(text: str) -> bool:
    """True if the text contains a known prompt-injection pattern."""
    lowered = text.lower()
    return any(re.search(pattern, lowered) for pattern in _INJECTION_PATTERNS)
