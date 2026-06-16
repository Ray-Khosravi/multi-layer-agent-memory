"""
Deterministic mock hotel search (Instructions section 12, Phase 11).

Same contract as the flight tool: a clearly-named mock, seeded by the request so
results are reproducible, with optional latency for the timeout test.
"""

import asyncio
import hashlib

from agent.schemas.travel import HotelOption
from tools.schemas import HotelSearchRequest, HotelSearchResult

_NOISE_LEVELS = ("quiet", "moderate", "lively")


def _seed(request: HotelSearchRequest) -> int:
    key = f"{request.city}|{request.check_in}|{request.check_out}"
    return int(hashlib.sha256(key.encode()).hexdigest(), 16)


class MockHotelSearchTool:
    name = "search_hotels"

    def __init__(self, *, latency_seconds: float = 0.0) -> None:
        self._latency = latency_seconds

    async def search(self, request: HotelSearchRequest) -> HotelSearchResult:
        if self._latency > 0:
            await asyncio.sleep(self._latency)

        seed = _seed(request)
        options: list[HotelOption] = []
        for i in range(3):
            options.append(
                HotelOption(
                    hotel_id=f"HT-{seed % 100000}-{i}",
                    name=f"{request.city} Hotel {i + 1}",
                    city=request.city,
                    price_per_night=90.0 + float((seed >> (i * 3)) % 160),
                    rating=round(3.5 + ((seed >> i) % 15) / 10.0, 1),
                    is_non_smoking=(seed + i) % 2 == 0,
                    near_public_transport=(seed + i) % 3 != 0,
                    noise_level=_NOISE_LEVELS[(seed + i) % len(_NOISE_LEVELS)],
                )
            )
        return HotelSearchResult(
            search_id=f"hs_{seed % 1000000}",
            city=request.city,
            options=options,
        )
