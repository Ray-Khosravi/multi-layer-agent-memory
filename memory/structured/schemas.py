"""
Structured user-profile schemas (Instructions section 7.3).

These are the exact, queryable facts about a user. Unlike long-term memory,
nothing here is approximate: a loyalty number is stored verbatim, not as a
vector. Every field is explicitly typed and validated.

Sensitive fields (loyalty numbers, etc.) are only ever written after explicit
user confirmation — that policy is enforced in the write pipeline, not here, but
the `verified` flag on a loyalty program records whether confirmation happened.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from core.clock import utc_now
from core.constants import STRUCTURED_PROFILE_SCHEMA_VERSION


class SeatPreference(StrEnum):
    AISLE = "aisle"
    WINDOW = "window"
    MIDDLE = "middle"
    NO_PREFERENCE = "no_preference"


class CabinClass(StrEnum):
    ECONOMY = "economy"
    PREMIUM_ECONOMY = "premium_economy"
    BUSINESS = "business"
    FIRST = "first"


class TravelPreferences(BaseModel):
    """Flight-related preferences."""

    model_config = ConfigDict(validate_assignment=True)

    preferred_airlines: list[str] = Field(default_factory=list)
    seat_preference: SeatPreference = Field(default=SeatPreference.NO_PREFERENCE)
    avoid_red_eye: bool = Field(default=False)
    cabin_preference: CabinClass = Field(default=CabinClass.ECONOMY)
    meal_preference: str | None = Field(default=None)


class HotelPreferences(BaseModel):
    """Hotel-related preferences."""

    model_config = ConfigDict(validate_assignment=True)

    room_type: str | None = Field(default=None)  # e.g. "non-smoking"
    noise_preference: str | None = Field(default=None)  # e.g. "quiet"
    location_preferences: list[str] = Field(default_factory=list)


class LoyaltyProgram(BaseModel):
    """A single loyalty-program membership.

    `verified` is False until the user explicitly confirms the number. The
    initial project never stores passport or payment data — only loyalty IDs.
    """

    model_config = ConfigDict(validate_assignment=True)

    member_id: str = Field(min_length=1)
    verified: bool = Field(default=False)


class Consent(BaseModel):
    """Per-user consent flags governing memory behavior."""

    model_config = ConfigDict(validate_assignment=True)

    personalization_enabled: bool = Field(default=True)
    long_term_memory_enabled: bool = Field(default=True)


class UserProfile(BaseModel):
    """The complete structured profile stored as one RedisJSON document.

    `version` supports optimistic concurrency: a writer reads the current
    version, and the write only succeeds if the stored version still matches.
    Partial updates (Phase 5) change individual paths without rewriting the
    whole document.
    """

    model_config = ConfigDict(validate_assignment=True)

    schema_version: str = Field(default=STRUCTURED_PROFILE_SCHEMA_VERSION)
    user_id: str

    preferred_language: str = Field(default="en")
    travel_preferences: TravelPreferences = Field(default_factory=TravelPreferences)
    hotel_preferences: HotelPreferences = Field(default_factory=HotelPreferences)
    loyalty_programs: dict[str, LoyaltyProgram] = Field(default_factory=dict)
    consent: Consent = Field(default_factory=Consent)

    # Optimistic-concurrency version; incremented on each successful write.
    version: int = Field(default=1, ge=1)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @classmethod
    def new_for_user(cls, user_id: str) -> "UserProfile":
        """Create a fresh default profile for a new user."""
        return cls(user_id=user_id)
