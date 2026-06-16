"""Unit tests for structured profile schemas."""

import pytest
from pydantic import ValidationError

from core.constants import STRUCTURED_PROFILE_SCHEMA_VERSION
from memory.structured.schemas import (
    CabinClass,
    Consent,
    LoyaltyProgram,
    SeatPreference,
    TravelPreferences,
    UserProfile,
)


@pytest.mark.unit
def test_new_profile_has_defaults() -> None:
    p = UserProfile.new_for_user("usr_1")
    assert p.user_id == "usr_1"
    assert p.schema_version == STRUCTURED_PROFILE_SCHEMA_VERSION
    assert p.preferred_language == "en"
    assert p.version == 1
    assert p.travel_preferences.seat_preference == SeatPreference.NO_PREFERENCE
    assert p.consent.personalization_enabled is True


@pytest.mark.unit
def test_full_profile_from_spec_example() -> None:
    p = UserProfile(
        user_id="user-123",
        travel_preferences=TravelPreferences(
            preferred_airlines=["Air Canada"],
            seat_preference=SeatPreference.AISLE,
            avoid_red_eye=True,
            cabin_preference=CabinClass.ECONOMY,
        ),
        loyalty_programs={"air_canada": LoyaltyProgram(member_id="AC-123456")},
    )
    assert p.travel_preferences.seat_preference == SeatPreference.AISLE
    assert p.loyalty_programs["air_canada"].member_id == "AC-123456"
    assert p.loyalty_programs["air_canada"].verified is False


@pytest.mark.unit
def test_invalid_seat_preference_rejected() -> None:
    with pytest.raises(ValidationError):
        TravelPreferences(seat_preference="couch")  # type: ignore[arg-type]


@pytest.mark.unit
def test_loyalty_member_id_required_non_empty() -> None:
    with pytest.raises(ValidationError):
        LoyaltyProgram(member_id="")


@pytest.mark.unit
def test_version_must_be_at_least_one() -> None:
    with pytest.raises(ValidationError):
        UserProfile(user_id="u", version=0)


@pytest.mark.unit
def test_partial_assignment_is_validated() -> None:
    """validate_assignment=True means bad field assignment raises immediately."""
    p = UserProfile.new_for_user("u")
    with pytest.raises(ValidationError):
        p.travel_preferences.seat_preference = "floor"  # type: ignore[assignment]


@pytest.mark.unit
def test_serialization_roundtrip() -> None:
    p = UserProfile.new_for_user("u")
    restored = UserProfile.model_validate(p.model_dump())
    assert restored == p


@pytest.mark.unit
def test_consent_defaults() -> None:
    c = Consent()
    assert c.personalization_enabled is True
    assert c.long_term_memory_enabled is True
