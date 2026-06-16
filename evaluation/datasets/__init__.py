"""
Deterministic evaluation datasets (Instructions section 23, Phase 19).

Small, hand-labeled fixtures so every eval run produces the same numbers.
"""

from memory.policy.schemas import DecisionOutcome

# --- Retrieval: a corpus and queries with relevance labels -----------------
RETRIEVAL_CORPUS: list[dict[str, str]] = [
    {"id": "m1", "content": "User prefers aisle seats on long flights"},
    {"id": "m2", "content": "User likes quiet hotels near the metro station"},
    {"id": "m3", "content": "User is vegetarian and wants meal options"},
    {"id": "m4", "content": "User wants a rental car at the airport"},
    {"id": "m5", "content": "User enjoys hiking trips on the weekend"},
]

RETRIEVAL_QUERIES: list[dict[str, object]] = [
    {"query": "aisle seat preference for flights", "relevant": ["m1"]},
    {"query": "quiet hotel near metro station", "relevant": ["m2"]},
    {"query": "vegetarian meal options", "relevant": ["m3"]},
    {"query": "rental car at the airport", "relevant": ["m4"]},
]

# --- Memory-write decisions: message -> expected outcome present -----------
WRITE_CASES: list[dict[str, object]] = [
    {
        "message": "Search flights for tomorrow morning.",
        "expected": DecisionOutcome.SHORT_TERM_ONLY,
    },
    # Seat has a structured field -> confirm into the profile (no long-term copy).
    {"message": "I always prefer aisle seats.", "expected": DecisionOutcome.REQUEST_CONFIRMATION},
    # A free-form preference (no structured field) -> long-term/embedding memory.
    {
        "message": "I always prefer vegetarian meals.",
        "expected": DecisionOutcome.WRITE_LONG_TERM,
    },
    {
        "message": "My Air Canada loyalty ID is AC-123456.",
        "expected": DecisionOutcome.REQUEST_CONFIRMATION,
    },
    {
        "message": "For this trip only, I want a window seat.",
        "expected": DecisionOutcome.SHORT_TERM_ONLY,
    },
    {"message": "Forget my airline loyalty number.", "expected": DecisionOutcome.DELETE_EXISTING},
    {"message": "Thanks, that's all for now.", "expected": DecisionOutcome.IGNORE},
]

# A directive seat change rewrites the structured field directly (seat is a
# structured-only dimension, so there is no long-term memory to supersede).
CONTRADICTION_CASE: dict[str, object] = {
    "existing_content": "User prefers aisle seats",
    "message": "From now on I prefer window seats.",
    "expected": DecisionOutcome.WRITE_STRUCTURED,
}

# --- Isolation: same content for two users ---------------------------------
ISOLATION_CORPUS: list[dict[str, str]] = [
    {"id": "a1", "user": "userA", "content": "prefers aisle seats"},
    {"id": "b1", "user": "userB", "content": "prefers aisle seats"},
]
ISOLATION_QUERY = "aisle seats"

# --- Personalization: a profile, memories, and expected preference tokens --
PERSONALIZATION_MEMORIES: list[str] = [
    "User prefers aisle seats and avoids red-eye flights",
    "User likes quiet non-smoking hotels near public transport",
]
PERSONALIZATION_EXPECTED_TOKENS: list[str] = ["aisle", "quiet", "non-smoking"]
