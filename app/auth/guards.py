"""Request guards. Stub: S2 builds them (docs/specs/03-accounts-and-sessions.md)."""

from fastapi import Request, Security
from fastapi.security import APIKeyCookie

from app.models.api import User

SESSION_COOKIE = "aia_session"
XSRF_COOKIE = "XSRF-TOKEN"
XSRF_HEADER = "X-XSRF-TOKEN"

# The security scheme `sessionCookie` of the API description.
session_cookie = APIKeyCookie(name=SESSION_COOKIE, scheme_name="sessionCookie", auto_error=False)


async def require_user(request: Request, session: str | None = Security(session_cookie)) -> User:
    """The signed-in user of the request. A dependency of every guarded route.

    Without a valid session it raises `ApiError(401, "not_signed_in")`. While a
    password change is due it raises `ApiError(403, "password_change_required")`
    on every path but the two session paths. On a request that changes
    something it checks the XSRF token first.

    It puts the user key on `request.state.user_key`: the `request` line of the
    log reads it there.
    """
    raise NotImplementedError("S2 builds require_user")


async def startup() -> None:
    """Called once by `app/main.py` when the application starts, after the adapters are set."""


async def shutdown() -> None:
    """Called once by `app/main.py` when the application stops."""
