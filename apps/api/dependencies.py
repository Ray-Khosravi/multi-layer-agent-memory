"""
FastAPI dependencies (Phase 15/17).

`get_context` exposes the wired AppContext. `get_principal` is the authentication
boundary: identity comes from the configured authenticator (dev header by
default, a real provider in production), never from the URL. `require_user_match`
is authorization: a caller may only act on their own user_id even though it
appears in the path. `enforce_rate_limit` caps request rate per principal.
"""

from typing import Annotated

from fastapi import Depends, Request

from apps.api.context import AppContext
from core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    DependencyUnavailableError,
    RateLimitError,
)


def get_context(request: Request) -> AppContext:
    context: AppContext | None = getattr(request.app.state, "context", None)
    if context is None:
        raise DependencyUnavailableError("Application context is not initialized")
    return context


def get_principal(request: Request) -> str:
    """Return the authenticated user_id via the configured authenticator."""
    context = get_context(request)
    user_id = context.authenticator.authenticate(request)
    if not user_id:
        raise AuthenticationError("Could not authenticate the request")
    return user_id


def require_user_match(user_id: str, principal: Annotated[str, Depends(get_principal)]) -> str:
    """Authorize: the path user_id must equal the authenticated principal."""
    if user_id != principal:
        raise AuthorizationError("You may only access your own data", details={"user_id": user_id})
    return user_id


async def enforce_rate_limit(request: Request) -> None:
    """Reject the request if the principal has exceeded the rate limit."""
    context = get_context(request)
    principal = get_principal(request)
    allowed = await context.rate_limiter.check(principal)
    if not allowed:
        raise RateLimitError("Rate limit exceeded", details={"principal": principal})


CurrentUser = Annotated[str, Depends(get_principal)]
Context = Annotated[AppContext, Depends(get_context)]
