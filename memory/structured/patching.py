"""
Partial-update helpers for structured profiles (Instructions section 7.3).

A partial update is expressed as a mapping of dotted paths to new values, e.g.

    {"travel_preferences.seat_preference": "window",
     "preferred_language": "fr"}

`apply_updates` produces a NEW, fully validated UserProfile with those updates
merged in. The repository validates with this BEFORE writing, so an invalid
value (e.g. an unknown seat preference) is rejected without ever touching Redis.
`to_json_path` converts a dotted path to the RedisJSON path the Lua script uses.
"""

from typing import Any

from memory.structured.schemas import UserProfile


def to_json_path(dotted: str) -> str:
    """Convert 'travel_preferences.seat_preference' to
    '$.travel_preferences.seat_preference'. Paths already starting with '$'
    are returned unchanged."""
    if dotted.startswith("$"):
        return dotted
    return "$." + dotted


def _set_nested(data: dict[str, Any], keys: list[str], value: Any) -> None:
    cursor = data
    for key in keys[:-1]:
        existing = cursor.get(key)
        if not isinstance(existing, dict):
            existing = {}
            cursor[key] = existing
        cursor = existing
    cursor[keys[-1]] = value


def apply_updates(profile: UserProfile, updates: dict[str, Any]) -> UserProfile:
    """Return a new validated UserProfile with `updates` applied.

    Raises pydantic ValidationError if any update produces an invalid profile.
    The original profile object is not mutated.
    """
    data = profile.model_dump(mode="json")
    for dotted, value in updates.items():
        _set_nested(data, dotted.split("."), value)
    return UserProfile.model_validate(data)
