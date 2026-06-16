"""
Authentication boundary (Instructions section 16/21, Phase 17).

An `Authenticator` turns an inbound request into a trusted user_id (or None).
This is the seam where a real identity provider (JWT validation, an IdP) plugs
in. Two implementations ship now:

  * DevHeaderAuthenticator — trusts the X-Dev-User-ID header. For local dev only;
    it must be disabled in production (APP_ENV=production).
  * StaticTokenAuthenticator — validates a Bearer token against a configured map.
    A minimal but real boundary: the caller proves possession of a secret token.

The principal returned here — never the URL — is the authority for authorization.
"""

from typing import Protocol, runtime_checkable

from starlette.requests import Request

from core.constants import HEADER_DEV_USER_ID


@runtime_checkable
class Authenticator(Protocol):
    def authenticate(self, request: Request) -> str | None: ...


class DevHeaderAuthenticator:
    """Trusts the dev identity header. Local development only."""

    def __init__(self, *, enabled: bool = True) -> None:
        self._enabled = enabled

    def authenticate(self, request: Request) -> str | None:
        if not self._enabled:
            return None
        return request.headers.get(HEADER_DEV_USER_ID)


class StaticTokenAuthenticator:
    """Validates `Authorization: Bearer <token>` against a token->user_id map."""

    def __init__(self, tokens: dict[str, str]) -> None:
        self._tokens = tokens

    def authenticate(self, request: Request) -> str | None:
        header = request.headers.get("Authorization", "")
        if not header.lower().startswith("bearer "):
            return None
        token = header[7:].strip()
        return self._tokens.get(token)


class ChainAuthenticator:
    """Tries each authenticator in order; first non-None principal wins."""

    def __init__(self, authenticators: list[Authenticator]) -> None:
        self._authenticators = authenticators

    def authenticate(self, request: Request) -> str | None:
        for authenticator in self._authenticators:
            principal = authenticator.authenticate(request)
            if principal:
                return principal
        return None
