"""
Tool input/output schemas (Instructions section 12).

Every tool takes a validated request and returns a validated result. Search
results wrap lists of the travel value objects from agent.schemas.travel. Trip
draft objects model the simulated booking lifecycle — no real purchase ever
occurs.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from agent.schemas.travel import FlightOption, HotelOption
from core.clock import utc_now


# --- Search inputs ---------------------------------------------------------
class FlightSearchRequest(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    departure_date: str = Field(min_length=1)
    return_date: str | None = Field(default=None)
    passengers: int = Field(default=1, ge=1, le=9)


class HotelSearchRequest(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    city: str = Field(min_length=1)
    check_in: str = Field(min_length=1)
    check_out: str = Field(min_length=1)
    guests: int = Field(default=1, ge=1, le=9)


# --- Search outputs --------------------------------------------------------
class FlightSearchResult(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    search_id: str
    origin: str
    destination: str
    options: list[FlightOption] = Field(default_factory=list)
    searched_at: datetime = Field(default_factory=utc_now)


class HotelSearchResult(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    search_id: str
    city: str
    options: list[HotelOption] = Field(default_factory=list)
    searched_at: datetime = Field(default_factory=utc_now)


# --- Trip draft ------------------------------------------------------------
class TripDraftStatus(StrEnum):
    CREATED = "created"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class TripDraft(BaseModel):
    """A simulated trip booking. `idempotency_key` lets a repeated confirm
    request avoid creating a second booking (Instructions section 20.3)."""

    model_config = ConfigDict(validate_assignment=True)

    trip_id: str
    user_id: str
    thread_id: str | None = Field(default=None)
    origin: str | None = Field(default=None)
    destination: str | None = Field(default=None)
    departure_date: str | None = Field(default=None)
    return_date: str | None = Field(default=None)
    selected_flight: FlightOption | None = Field(default=None)
    selected_hotel: HotelOption | None = Field(default=None)
    status: TripDraftStatus = Field(default=TripDraftStatus.CREATED)
    idempotency_key: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    confirmed_at: datetime | None = Field(default=None)
