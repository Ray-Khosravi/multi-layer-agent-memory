"""
Travel tool service (Instructions section 12, Phase 11).

Wraps the mock tools and the draft store with the cross-cutting concerns every
tool must have: a timeout, structured errors, and an audit record for EVERY
execution (success or failure). The audit is what proves a failed tool did not
silently "succeed" and write a false memory.

`episodic_memory_content` builds the text for a long-term memory of a COMPLETED
trip. It is only meant to be called after a successful confirm, so a failed tool
can never produce a success memory.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from core.clock import SYSTEM_CLOCK, Clock
from core.exceptions import MemoraError
from tools.audit import (
    InMemoryToolAudit,
    ToolAuditSink,
    ToolExecutionRecord,
)
from tools.errors import ToolExecutionStatus, ToolTimeoutError
from tools.schemas import (
    FlightSearchRequest,
    FlightSearchResult,
    HotelSearchRequest,
    HotelSearchResult,
    TripDraft,
)
from tools.travel.mock_flights import MockFlightSearchTool
from tools.travel.mock_hotels import MockHotelSearchTool
from tools.travel.trip_drafts import TripDraftStore

T = TypeVar("T")


def episodic_memory_content(draft: TripDraft) -> str:
    """Text for a long-term episodic memory of a confirmed trip."""
    route = f"{draft.origin or '?'} to {draft.destination or '?'}"
    airline = draft.selected_flight.airline if draft.selected_flight else "unknown airline"
    return f"Completed a confirmed trip from {route} on {airline}."


class TravelToolService:
    def __init__(
        self,
        *,
        flight_tool: MockFlightSearchTool | None = None,
        hotel_tool: MockHotelSearchTool | None = None,
        draft_store: TripDraftStore | None = None,
        audit: ToolAuditSink | None = None,
        timeout_seconds: float = 10.0,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._flight_tool = flight_tool or MockFlightSearchTool()
        self._hotel_tool = hotel_tool or MockHotelSearchTool()
        self._drafts = draft_store or TripDraftStore(clock=clock)
        self._audit: ToolAuditSink = audit or InMemoryToolAudit()
        self._timeout = timeout_seconds
        self._clock = clock

    @property
    def drafts(self) -> TripDraftStore:
        return self._drafts

    async def _run(
        self,
        tool_name: str,
        operation: Callable[[], Awaitable[T]],
        *,
        user_id: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> T:
        """Execute a tool operation with a timeout and an audit record."""
        started = self._clock.now()
        status = ToolExecutionStatus.SUCCEEDED
        error_type: str | None = None
        try:
            return await asyncio.wait_for(operation(), timeout=self._timeout)
        except TimeoutError as exc:
            status = ToolExecutionStatus.TIMED_OUT
            error_type = "timeout"
            raise ToolTimeoutError(
                f"Tool {tool_name} timed out", details={"tool": tool_name}
            ) from exc
        except MemoraError as exc:
            status = ToolExecutionStatus.FAILED
            error_type = exc.error_code
            raise
        finally:
            completed = self._clock.now()
            await self._audit.record(
                ToolExecutionRecord(
                    tool_name=tool_name,
                    user_id=user_id,
                    thread_id=thread_id,
                    request_id=request_id,
                    status=status,
                    error_type=error_type,
                    duration_ms=(completed - started).total_seconds() * 1000.0,
                    idempotency_key=idempotency_key,
                    started_at=started,
                    completed_at=completed,
                )
            )

    async def search_flights(
        self,
        request: FlightSearchRequest,
        *,
        user_id: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
    ) -> FlightSearchResult:
        return await self._run(
            "search_flights",
            lambda: self._flight_tool.search(request),
            user_id=user_id,
            thread_id=thread_id,
            request_id=request_id,
        )

    async def search_hotels(
        self,
        request: HotelSearchRequest,
        *,
        user_id: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
    ) -> HotelSearchResult:
        return await self._run(
            "search_hotels",
            lambda: self._hotel_tool.search(request),
            user_id=user_id,
            thread_id=thread_id,
            request_id=request_id,
        )

    async def confirm_trip_draft(
        self,
        trip_id: str,
        *,
        idempotency_key: str,
        user_id: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
    ) -> TripDraft:
        async def _confirm() -> TripDraft:
            return self._drafts.confirm(trip_id, idempotency_key=idempotency_key)

        return await self._run(
            "confirm_trip_draft",
            _confirm,
            user_id=user_id,
            thread_id=thread_id,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
