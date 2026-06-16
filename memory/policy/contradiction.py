"""
Contradiction detection (Instructions section 7.2, Phase 3).

Deterministic check: a new statement contradicts an existing memory when both
describe the same preference dimension but assign it different values. Example:

    existing: "User prefers aisle seats"   → (seat_preference, aisle)
    new:      "I now prefer window seats"  → (seat_preference, window)
    → contradiction on seat_preference.

This is intentionally conservative. It only fires on dimensions it understands,
so it never wrongly supersedes an unrelated memory.
"""

from memory.long_term.schema import LongTermMemory, MemoryStatus
from memory.policy.extraction import extract_preference_dimension


def detect_contradiction(
    new_content: str, existing_memories: list[LongTermMemory]
) -> LongTermMemory | None:
    """Return the active memory that `new_content` contradicts, or None.

    Only ACTIVE memories are considered — a superseded memory cannot be
    contradicted again.
    """
    new_dim = extract_preference_dimension(new_content)
    if new_dim is None:
        return None

    new_key, new_value = new_dim
    for memory in existing_memories:
        if memory.status != MemoryStatus.ACTIVE:
            continue
        existing_dim = extract_preference_dimension(memory.content)
        if existing_dim is None:
            continue
        existing_key, existing_value = existing_dim
        if existing_key == new_key and existing_value != new_value:
            return memory
    return None
