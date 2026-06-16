"""
Travel domain value objects.

These are the shared, validated shapes for flights, hotels, and a planned trip.
Tool search results (tools/schemas.py) wrap lists of these. They contain no
business logic — just typed, immutable-ish data.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TripStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class FlightOption(BaseModel):
    """A single flight result returned by a flight-search tool."""

    model_config = ConfigDict(validate_assignment=True)

    flight_id: str
    airline: str
    origin: str
    destination: str
    departure_time: datetime
    arrival_time: datetime
    price: float = Field(ge=0.0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    seat_class: str = Field(default="economy")
    is_red_eye: bool = Field(default=False)
    stops: int = Field(default=0, ge=0)


class HotelOption(BaseModel):
    """A single hotel result returned by a hotel-search tool."""

    model_config = ConfigDict(validate_assignment=True)

    hotel_id: str
    name: str
    city: str
    price_per_night: float = Field(ge=0.0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    rating: float = Field(default=0.0, ge=0.0, le=5.0)
    is_non_smoking: bool = Field(default=True)
    near_public_transport: bool = Field(default=False)
    noise_level: str = Field(default="unknown")


class Trip(BaseModel):
    """A user's planned trip, composing a selected flight and hotel.

    Selections are optional because a trip is built incrementally as the
    conversation progresses.
    """

    model_config = ConfigDict(validate_assignment=True)

    trip_id: str
    user_id: str
    origin: str | None = Field(default=None)
    destination: str | None = Field(default=None)
    departure_date: str | None = Field(default=None)
    return_date: str | None = Field(default=None)
    selected_flight: FlightOption | None = Field(default=None)
    selected_hotel: HotelOption | None = Field(default=None)
    status: TripStatus = Field(default=TripStatus.DRAFT)
