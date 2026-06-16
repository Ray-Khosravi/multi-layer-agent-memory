"""Unit tests for the mock travel tools (Phase 11). No infrastructure."""

import pytest

from core.exceptions import NotFoundError, ToolValidationError, UnknownToolError
from tools.audit import InMemoryToolAudit
from tools.errors import ToolExecutionStatus, ToolTimeoutError
from tools.registry import ToolRegistry
from tools.schemas import FlightSearchRequest, HotelSearchRequest
from tools.travel.mock_flights import MockFlightSearchTool
from tools.travel.service import TravelToolService, episodic_memory_content

pytestmark = pytest.mark.unit


def _flight_request() -> FlightSearchRequest:
    return FlightSearchRequest(origin="YYZ", destination="FCO", departure_date="2026-09-10")


# --- Successful tool -------------------------------------------------------
async def test_flight_search_succeeds_and_is_deterministic() -> None:
    audit = InMemoryToolAudit()
    service = TravelToolService(audit=audit)
    first = await service.search_flights(_flight_request())
    second = await service.search_flights(_flight_request())

    assert len(first.options) == 3
    # Deterministic: identical request -> identical options.
    assert [o.flight_id for o in first.options] == [o.flight_id for o in second.options]
    assert audit.records[-1].status == ToolExecutionStatus.SUCCEEDED


async def test_hotel_search_succeeds() -> None:
    service = TravelToolService()
    result = await service.search_hotels(
        HotelSearchRequest(city="Rome", check_in="2026-09-10", check_out="2026-09-17")
    )
    assert len(result.options) == 3
    assert all(o.city == "Rome" for o in result.options)


# --- Timeout ---------------------------------------------------------------
async def test_flight_search_times_out() -> None:
    audit = InMemoryToolAudit()
    service = TravelToolService(
        flight_tool=MockFlightSearchTool(latency_seconds=0.2),
        audit=audit,
        timeout_seconds=0.05,
    )
    with pytest.raises(ToolTimeoutError):
        await service.search_flights(_flight_request())
    assert audit.records[-1].status == ToolExecutionStatus.TIMED_OUT


# --- Validation failure ----------------------------------------------------
async def test_registry_rejects_invalid_input() -> None:
    service = TravelToolService()
    registry = ToolRegistry()
    registry.register("search_flights", FlightSearchRequest, service.search_flights)

    with pytest.raises(ToolValidationError):
        await registry.execute(
            "search_flights", {"origin": "", "destination": "FCO", "departure_date": "x"}
        )


async def test_registry_rejects_unknown_tool() -> None:
    registry = ToolRegistry()
    with pytest.raises(UnknownToolError):
        await registry.execute("definitely_not_a_tool", {})


async def test_registry_executes_known_tool() -> None:
    service = TravelToolService()
    registry = ToolRegistry()
    registry.register("search_hotels", HotelSearchRequest, service.search_hotels)
    result = await registry.execute(
        "search_hotels", {"city": "Rome", "check_in": "2026-09-10", "check_out": "2026-09-17"}
    )
    assert len(result.options) == 3


# --- Duplicate confirmation (idempotency) ----------------------------------
async def test_duplicate_confirmation_is_idempotent() -> None:
    service = TravelToolService()
    draft = service.drafts.create(user_id="A", origin="YYZ", destination="FCO")

    first = await service.confirm_trip_draft(draft.trip_id, idempotency_key="idem-1")
    confirmed_at = first.confirmed_at
    second = await service.confirm_trip_draft(draft.trip_id, idempotency_key="idem-1")

    assert first.trip_id == second.trip_id
    assert second.status.value == "confirmed"
    # The second confirm did not re-run the side effect.
    assert second.confirmed_at == confirmed_at


# --- Failed tool does not produce a success memory -------------------------
async def test_failed_confirm_does_not_create_success_memory() -> None:
    audit = InMemoryToolAudit()
    service = TravelToolService(audit=audit)

    with pytest.raises(NotFoundError):
        await service.confirm_trip_draft("trip_missing", idempotency_key="idem-x")

    # The execution is recorded as failed, not succeeded.
    assert audit.records[-1].status == ToolExecutionStatus.FAILED
    # No confirmed draft exists, so no episodic memory could be built.
    assert service.drafts.get("trip_missing") is None


async def test_episodic_memory_only_describes_confirmed_trip() -> None:
    service = TravelToolService()
    draft = service.drafts.create(user_id="A", origin="Toronto", destination="Rome")
    await service.confirm_trip_draft(draft.trip_id, idempotency_key="idem-2")
    confirmed = service.drafts.get(draft.trip_id)
    assert confirmed is not None
    content = episodic_memory_content(confirmed)
    assert "Toronto" in content
    assert "Rome" in content
