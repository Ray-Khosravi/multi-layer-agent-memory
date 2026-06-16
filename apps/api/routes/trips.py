"""Travel tool endpoints (Instructions section 16, Phase 15)."""

from fastapi import APIRouter, Header
from pydantic import BaseModel, Field

from apps.api.dependencies import Context, CurrentUser
from apps.api.idempotency import run_idempotent
from core.constants import HEADER_IDEMPOTENCY_KEY
from tools.schemas import FlightSearchRequest

router = APIRouter(prefix="/api/v1/trips", tags=["trips"])


class TripSearchRequest(BaseModel):
    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    departure_date: str = Field(min_length=1)
    return_date: str | None = None


class DraftRequest(BaseModel):
    origin: str | None = None
    destination: str | None = None
    departure_date: str | None = None


@router.post("/search")
async def search_trips(body: TripSearchRequest, context: Context, principal: CurrentUser) -> dict:
    result = await context.tool_service.search_flights(
        FlightSearchRequest(
            origin=body.origin,
            destination=body.destination,
            departure_date=body.departure_date,
            return_date=body.return_date,
        ),
        user_id=principal,
    )
    return result.model_dump(mode="json")


@router.post("/drafts", status_code=201)
async def create_draft(body: DraftRequest, context: Context, principal: CurrentUser) -> dict:
    draft = context.tool_service.drafts.create(
        user_id=principal,
        origin=body.origin,
        destination=body.destination,
        departure_date=body.departure_date,
    )
    return draft.model_dump(mode="json")


@router.post("/drafts/{trip_id}/confirm")
async def confirm_draft(
    trip_id: str,
    context: Context,
    principal: CurrentUser,
    idempotency_key: str | None = Header(default=None, alias=HEADER_IDEMPOTENCY_KEY),
) -> dict:
    async def _operation() -> dict:
        confirmed = await context.tool_service.confirm_trip_draft(
            trip_id, idempotency_key=idempotency_key or trip_id, user_id=principal
        )
        return confirmed.model_dump(mode="json")

    return await run_idempotent(
        context, key=idempotency_key, user_id=principal, operation=_operation
    )
