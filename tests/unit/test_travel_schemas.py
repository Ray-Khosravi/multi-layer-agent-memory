"""Unit tests for travel value objects and tool schemas."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from agent.schemas.travel import FlightOption, HotelOption, Trip, TripStatus
from tools.schemas import (
    FlightSearchRequest,
    FlightSearchResult,
    HotelSearchResult,
    TripDraft,
    TripDraftStatus,
)


def _flight() -> FlightOption:
    return FlightOption(
        flight_id="f1",
        airline="Air Canada",
        origin="YYZ",
        destination="FCO",
        departure_time=datetime(2026, 9, 10, 8, 0, tzinfo=UTC),
        arrival_time=datetime(2026, 9, 10, 22, 0, tzinfo=UTC),
        price=950.0,
    )


@pytest.mark.unit
def test_flight_option_valid() -> None:
    f = _flight()
    assert f.currency == "USD"
    assert f.stops == 0


@pytest.mark.unit
def test_negative_price_rejected() -> None:
    with pytest.raises(ValidationError):
        HotelOption(hotel_id="h1", name="X", city="Rome", price_per_night=-5.0)


@pytest.mark.unit
def test_rating_capped_at_five() -> None:
    with pytest.raises(ValidationError):
        HotelOption(hotel_id="h1", name="X", city="Rome", price_per_night=100.0, rating=6.0)


@pytest.mark.unit
def test_currency_must_be_three_chars() -> None:
    with pytest.raises(ValidationError):
        FlightOption(
            flight_id="f",
            airline="AC",
            origin="A",
            destination="B",
            departure_time=datetime(2026, 1, 1, tzinfo=UTC),
            arrival_time=datetime(2026, 1, 1, tzinfo=UTC),
            price=1.0,
            currency="DOLLARS",
        )


@pytest.mark.unit
def test_trip_defaults_to_draft() -> None:
    t = Trip(trip_id="trip_1", user_id="u")
    assert t.status == TripStatus.DRAFT
    assert t.selected_flight is None


@pytest.mark.unit
def test_flight_search_request_validation() -> None:
    req = FlightSearchRequest(origin="YYZ", destination="FCO", departure_date="2026-09-10")
    assert req.passengers == 1
    with pytest.raises(ValidationError):
        FlightSearchRequest(origin="", destination="FCO", departure_date="2026-09-10")


@pytest.mark.unit
def test_flight_search_result_wraps_options() -> None:
    res = FlightSearchResult(search_id="s1", origin="YYZ", destination="FCO", options=[_flight()])
    assert len(res.options) == 1
    assert res.options[0].airline == "Air Canada"


@pytest.mark.unit
def test_hotel_search_result_default_empty() -> None:
    res = HotelSearchResult(search_id="s1", city="Rome")
    assert res.options == []


@pytest.mark.unit
def test_trip_draft_lifecycle_status() -> None:
    draft = TripDraft(trip_id="trip_1", user_id="u")
    assert draft.status == TripDraftStatus.CREATED
    assert draft.confirmed_at is None


@pytest.mark.unit
def test_trip_draft_serialization_roundtrip() -> None:
    draft = TripDraft(trip_id="trip_1", user_id="u", selected_flight=_flight())
    restored = TripDraft.model_validate(draft.model_dump())
    assert restored.selected_flight is not None
    assert restored.selected_flight.flight_id == "f1"
