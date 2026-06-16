"""
Trip draft store (Instructions section 12 and 20.3, Phase 11).

In-memory for now (Phase 14 moves drafts to PostgreSQL). The important behaviors
are:

  * create makes a draft in CREATED status,
  * confirm is IDEMPOTENT: confirming again with the same idempotency key returns
    the same result and never books twice,
  * confirming an already-confirmed draft is safe (no double side effect).

No real purchase ever happens; this only simulates a booking lifecycle.
"""

from agent.schemas.travel import FlightOption, HotelOption
from core.clock import SYSTEM_CLOCK, Clock
from core.exceptions import NotFoundError
from core.ids import new_trip_id
from tools.schemas import TripDraft, TripDraftStatus


class TripDraftStore:
    def __init__(self, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._clock = clock
        self._drafts: dict[str, TripDraft] = {}
        # Maps an idempotency key to the trip_id it produced.
        self._idempotency: dict[str, str] = {}

    def create(
        self,
        *,
        user_id: str,
        thread_id: str | None = None,
        origin: str | None = None,
        destination: str | None = None,
        departure_date: str | None = None,
        return_date: str | None = None,
        selected_flight: FlightOption | None = None,
        selected_hotel: HotelOption | None = None,
    ) -> TripDraft:
        draft = TripDraft(
            trip_id=new_trip_id(),
            user_id=user_id,
            thread_id=thread_id,
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            return_date=return_date,
            selected_flight=selected_flight,
            selected_hotel=selected_hotel,
            status=TripDraftStatus.CREATED,
            created_at=self._clock.now(),
        )
        self._drafts[draft.trip_id] = draft
        return draft

    def get(self, trip_id: str) -> TripDraft | None:
        return self._drafts.get(trip_id)

    def confirm(self, trip_id: str, *, idempotency_key: str) -> TripDraft:
        """Confirm a draft. Idempotent on idempotency_key."""
        if idempotency_key in self._idempotency:
            return self._drafts[self._idempotency[idempotency_key]]

        draft = self._drafts.get(trip_id)
        if draft is None:
            raise NotFoundError("Trip draft not found", details={"trip_id": trip_id})

        if draft.status != TripDraftStatus.CONFIRMED:
            draft.status = TripDraftStatus.CONFIRMED
            draft.confirmed_at = self._clock.now()
            draft.idempotency_key = idempotency_key
        self._idempotency[idempotency_key] = trip_id
        return draft

    def cancel(self, trip_id: str) -> TripDraft:
        draft = self._drafts.get(trip_id)
        if draft is None:
            raise NotFoundError("Trip draft not found", details={"trip_id": trip_id})
        draft.status = TripDraftStatus.CANCELLED
        return draft
