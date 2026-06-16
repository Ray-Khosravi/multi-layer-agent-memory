"""Structured profile endpoints (Instructions section 16, Phase 15)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from apps.api.dependencies import Context, require_user_match

router = APIRouter(prefix="/api/v1/users", tags=["profiles"])

# Authorize every route: the path user_id must equal the authenticated principal.
AuthorizedUser = Annotated[str, Depends(require_user_match)]


class ProfilePatchRequest(BaseModel):
    updates: dict[str, Any] = Field(min_length=1)
    expected_version: int = Field(ge=1)


@router.get("/{user_id}/profile")
async def get_profile(user_id: AuthorizedUser, context: Context) -> dict:
    profile = await context.profile_repo.get_or_create(user_id)
    return profile.model_dump(mode="json")


@router.patch("/{user_id}/profile")
async def patch_profile(
    user_id: AuthorizedUser, body: ProfilePatchRequest, context: Context
) -> dict:
    updated = await context.profile_repo.patch(
        user_id, updates=body.updates, expected_version=body.expected_version
    )
    return updated.model_dump(mode="json")
