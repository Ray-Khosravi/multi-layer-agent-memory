"""
Deterministic mock flight search (Instructions section 12, Phase 11).

Clearly a mock — performs no real lookup and books nothing. Given the same
request it returns the same options (seeded by the request), which is what makes
tests and evaluation reproducible. An optional latency lets tests exercise the
timeout path.
"""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta

from agent.schemas.travel import FlightOption
from tools.schemas import FlightSearchRequest, FlightSearchResult

_AIRLINES = ("Air Canada", "United", "Lufthansa")
_DEPARTURE_HOURS = (8, 14, 23)  # last one is a red-eye


def _seed(request: FlightSearchRequest) -> int:
    key = f"{request.origin}|{request.destination}|{request.departure_date}"
    return int(hashlib.sha256(key.encode()).hexdigest(), 16)


def _parse_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return datetime(2026, 1, 1, tzinfo=UTC)


class MockFlightSearchTool:
    name = "search_flights"

    def __init__(self, *, latency_seconds: float = 0.0) -> None:
        self._latency = latency_seconds

    async def search(self, request: FlightSearchRequest) -> FlightSearchResult:
        if self._latency > 0:
            await asyncio.sleep(self._latency)

        seed = _seed(request)
        base = _parse_date(request.departure_date)
        options: list[FlightOption] = []
        for i, hour in enumerate(_DEPARTURE_HOURS):
            departure = base.replace(hour=hour, minute=0)
            arrival = departure + timedelta(hours=8 + i)
            price = 600.0 + float((seed >> (i * 4)) % 400)
            options.append(
                FlightOption(
                    flight_id=f"FL-{seed % 100000}-{i}",
                    airline=_AIRLINES[(seed + i) % len(_AIRLINES)],
                    origin=request.origin,
                    destination=request.destination,
                    departure_time=departure,
                    arrival_time=arrival,
                    price=price,
                    is_red_eye=hour >= 22 or hour <= 5,
                    stops=i % 2,
                )
            )
        return FlightSearchResult(
            search_id=f"fs_{seed % 1000000}",
            origin=request.origin,
            destination=request.destination,
            options=options,
        )
